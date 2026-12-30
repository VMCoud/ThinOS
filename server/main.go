package main

import (
	"crypto/rand"
	"crypto/subtle"
	"encoding/base64"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"log"
	"mime"
	"net/http"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"time"
)

type service struct {
	fleet, dir string
	agent      *agent
	db         *store
	auth       authentication
	viewer     string
	seat       string
	secrets    sync.Map
	static     http.Handler
	port       int
}

func tokenFile(dir, name string) (string, error) {
	filename := filepath.Join(dir, name+".token")
	if _, err := os.Lstat(filename); errors.Is(err, os.ErrNotExist) {
		// Publish a complete, synced token without replacing another
		// process's token if both start against a new state directory.
		out, err := os.CreateTemp(dir, "."+name+"-*")
		if err != nil {
			return "", err
		}
		defer os.Remove(out.Name())
		var key [32]byte
		rand.Read(key[:])
		_, err = fmt.Fprintln(out, base64.RawURLEncoding.EncodeToString(key[:]))
		if err == nil {
			err = out.Sync()
		}
		if err = errors.Join(err, out.Close()); err != nil {
			return "", err
		}
		if err = os.Link(out.Name(), filename); err != nil && !errors.Is(err, os.ErrExist) {
			return "", err
		}
	}
	info, err := os.Lstat(filename)
	if err != nil {
		return "", err
	}
	if !info.Mode().IsRegular() || (runtime.GOOS != "windows" && info.Mode().Perm()&0077 != 0) {
		return "", fmt.Errorf("%s 令牌必须为私有普通文件", name)
	}
	data, err := os.ReadFile(filename)
	if err != nil {
		return "", err
	}
	token := strings.TrimSpace(string(data))
	raw, err := base64.RawURLEncoding.Strict().DecodeString(token)
	if err != nil || len(raw) != 32 || len(token) != 43 {
		return "", fmt.Errorf("%s 令牌格式错误", name)
	}
	return token, nil
}

func respond(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}
func failure(w http.ResponseWriter, status int, msg string) {
	respond(w, status, map[string]string{"error": msg})
}

func (s *service) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	h := w.Header()
	h.Set("Cache-Control", "no-store")
	h.Set("X-Content-Type-Options", "nosniff")
	h.Set("Referrer-Policy", "no-referrer")
	h.Set("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")
	port := ":" + strconv.Itoa(s.port)
	origin := r.Header.Get("Origin")
	if s.fleet != "" {
		if r.TLS == nil || r.Host != s.fleet || (origin != "" && origin != "https://"+r.Host) {
			failure(w, 403, "管理中心地址无效")
			return
		}
		if r.URL.Path == "/api/fleet" || strings.HasPrefix(r.URL.Path, "/api/fleet/") {
			s.manage(w, r)
			return
		}
		if r.URL.Path == "/api/config" {
			http.NotFound(w, r)
			return
		}
	} else if (r.Host != "127.0.0.1"+port && r.Host != "localhost"+port) || (origin != "" && origin != "http://"+r.Host) {
		failure(w, 403, "请通过本机地址访问")
		return
	}
	if r.URL.Path == "/api/mode" {
		respond(w, 200, map[string]bool{"fleet": s.fleet != ""})
		return
	}
	if s.agent != nil && (r.URL.Path == "/api/seat" || r.URL.Path == "/api/bind" || r.URL.Path == "/api/health") {
		s.localAgent(w, r)
		return
	}
	switch r.URL.Path {
	case "/api/login", "/api/password", "/api/logout":
		s.account(w, r)
		return
	}
	if r.URL.Path != "/api/config" {
		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			w.WriteHeader(405)
			return
		}
		if r.URL.Path == "/" || strings.HasPrefix(r.URL.Path, "/assets/") || r.URL.Path == "/favicon.svg" {
			s.static.ServeHTTP(w, r)
		} else {
			http.NotFound(w, r)
		}
		return
	}
	token := bearer(r)
	viewer := token != "" && subtle.ConstantTimeCompare([]byte(token), []byte(s.viewer)) == 1
	admin := !viewer && s.validSession(token)
	if !admin && !viewer {
		h.Set("WWW-Authenticate", "Bearer")
		failure(w, 401, "登录已失效，请重新登录")
		return
	}
	if admin {
		h.Set("X-ThinOS-Role", "admin")
	} else {
		h.Set("X-ThinOS-Role", "viewer")
	}
	var c Config
	var err error
	switch r.Method {
	case http.MethodGet:
		c, err = s.db.load(r.Context())
	case http.MethodPut:
		if !admin {
			failure(w, 403, "需要管理员权限")
			return
		}
		mt, _, parseErr := mime.ParseMediaType(r.Header.Get("Content-Type"))
		if len(r.Header.Values("Content-Type")) != 1 || parseErr != nil || mt != "application/json" {
			failure(w, 415, "请提交 JSON 配置")
			return
		}
		body, readErr := io.ReadAll(http.MaxBytesReader(w, r.Body, 128<<10))
		if readErr != nil {
			failure(w, 400, "无法读取配置或配置过大")
			return
		}
		c, err = parseConfig(body)
		if err != nil {
			failure(w, 400, err.Error())
			return
		}
		c, err = s.db.save(r.Context(), c)
		if errors.Is(err, errConflict) {
			failure(w, 409, err.Error())
			return
		}
	default:
		h.Set("Allow", "GET, PUT")
		failure(w, 405, "不支持该操作")
		return
	}
	if err != nil {
		failure(w, 500, "配置读写失败，请检查磁盘与服务状态")
		return
	}
	respond(w, 200, c)
}

func run() error {
	dir := flag.String("state", "state", "私有状态目录，不能位于 Web 目录内")
	web := flag.String("web", "web/dist", "由 Vite 构建的静态页面")
	port := flag.Int("port", 8765, "本机 HTTP 端口")
	initOnly := flag.Bool("init", false, "仅初始化令牌和数据库")
	setAdmin := flag.Bool("set-admin", false, "通过标准输入设置管理员账号")
	fleet := flag.String("fleet", "", "集中管理 HTTPS 主机名:端口")
	listen := flag.String("listen", "", "管理中心监听地址")
	cert := flag.String("cert", "", "HTTPS 证书")
	key := flag.String("key", "", "HTTPS 私钥")
	flag.Parse()
	if *port < 1024 || *port > 65535 {
		return errors.New("无效端口")
	}
	if err := os.MkdirAll(*dir, 0700); err != nil {
		return err
	}
	info, err := os.Stat(*dir)
	if err != nil {
		return err
	}
	if !info.IsDir() || (runtime.GOOS != "windows" && info.Mode().Perm()&0077 != 0) {
		return errors.New("状态目录必须为私有目录 (0700)")
	}
	viewer, err := tokenFile(*dir, "viewer")
	if err != nil {
		return err
	}
	seat, err := tokenFile(*dir, "seat")
	if err != nil {
		return err
	}
	db, err := openStore(filepath.Join(*dir, "config.db"))
	if err != nil {
		return err
	}
	defer db.Close()
	if *setAdmin {
		var name, secret string
		if err := readFields(os.Stdin, map[string]any{"username": &name, "password": &secret}); err != nil {
			return err
		}
		return db.setAdmin(name, secret, "")
	}
	if *initOnly {
		log.Print("配置目录已初始化：", *dir)
		return nil
	}
	if _, err = os.Stat(filepath.Join(*web, "index.html")); err != nil {
		return err
	}
	root, err := os.OpenRoot(*web)
	if err != nil {
		return err
	}
	defer root.Close()
	addr := "127.0.0.1:" + strconv.Itoa(*port)
	handler := &service{db: db, viewer: viewer, seat: seat, static: http.FileServerFS(root.FS()), port: *port, dir: *dir, fleet: *fleet}
	if *fleet != "" {
		if *listen == "" || *cert == "" || *key == "" {
			return errors.New("管理中心需要监听地址和 TLS 证书")
		}
		if err = initFleet(db); err != nil {
			return err
		}
		addr = *listen
		go handler.maintain()
	} else {
		handler.agent, err = newAgent(db, *dir, filepath.Dir(filepath.Clean(*web)))
		if err != nil {
			return err
		}
		go handler.agent.loop()
	}
	srv := &http.Server{
		Addr: addr, Handler: handler,
		ReadHeaderTimeout: 3 * time.Second, ReadTimeout: 8 * time.Second, WriteTimeout: 10 * time.Second,
		IdleTimeout: 30 * time.Second, MaxHeaderBytes: 16 << 10,
	}
	if *fleet != "" {
		srv.ReadTimeout = 5 * time.Minute
		srv.WriteTimeout = 6 * time.Minute
		log.Printf("ThinOS Fleet https://%s/", *fleet)
		return srv.ListenAndServeTLS(*cert, *key)
	}
	log.Printf("ThinOS Manager http://%s/ （状态目录：%s）", addr, *dir)
	return srv.ListenAndServe()
}

func main() {
	if err := run(); err != nil {
		log.Fatal(err)
	}
}
