package main

import (
	"bytes"
	"context"
	"crypto/subtle"
	"crypto/tls"
	"crypto/x509"
	"database/sql"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

type binding struct{ URL, Name, Code, Token string }
type agent struct {
	db           *store
	dir, version string
	client       *http.Client
	mu           sync.Mutex
	state        string
	seen         int64
	info         map[string]string
	pending      *task
	confirm      string
}

func newAgent(db *store, dir, web string) (*agent, error) {
	_, err := db.Exec(`CREATE TABLE IF NOT EXISTS binding(id INTEGER PRIMARY KEY, url TEXT, name TEXT, code TEXT, token TEXT);
 CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, state TEXT NOT NULL, detail TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS outgoing(id TEXT PRIMARY KEY);
 UPDATE receipts SET state='unknown',detail='终端重启，未重复执行' WHERE state='running' AND detail!='升级中';`)
	if err != nil {
		return nil, err
	}
	transport := http.DefaultTransport.(*http.Transport).Clone()
	transport.Proxy = nil
	ca, err := os.ReadFile(filepath.Join(dir, "manager-ca.pem"))
	if err == nil {
		pool := x509.NewCertPool()
		if !pool.AppendCertsFromPEM(ca) {
			return nil, errors.New("管理中心 CA 无效")
		}
		transport.TLSClientConfig = &tls.Config{RootCAs: pool, MinVersion: tls.VersionTLS12}
	} else if !os.IsNotExist(err) {
		return nil, err
	}
	client := &http.Client{Transport: transport, Timeout: 5 * time.Minute, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	version, _ := os.ReadFile(filepath.Join(filepath.Dir(web), "VERSION"))
	return &agent{db: db, dir: dir, client: client, version: strings.TrimSpace(string(version)), state: "未绑定"}, nil
}

func (a *agent) binding() (binding, error) {
	var b binding
	err := a.db.QueryRow("SELECT url,name,code,token FROM binding WHERE id=1").Scan(&b.URL, &b.Name, &b.Code, &b.Token)
	return b, err
}

func (s *service) localAgent(w http.ResponseWriter, r *http.Request) {
	a := s.agent
	token := bearer(r)
	if r.URL.Path == "/api/health" {
		a.mu.Lock()
		ready := time.Now().Unix()-a.seen < 15
		a.mu.Unlock()
		respond(w, 200, map[string]any{"ready": ready, "version": a.version})
		return
	}
	if r.URL.Path == "/api/bind" {
		if !s.validSession(token) {
			failure(w, 401, "请解锁管理员")
			return
		}
		if r.Method == "POST" {
			var b binding
			if decodeBody(w, r, &b) != nil {
				failure(w, 400, "绑定信息无效")
				return
			}
			u, err := url.Parse(b.URL)
			if err != nil || u.Scheme != "https" || u.Hostname() == "" || u.User != nil || u.String() != "https://"+u.Host || !validText(b.Name, 64) || len(b.Code) != 43 {
				failure(w, 400, "请填写 HTTPS 地址、终端名称及一次性注册码")
				return
			}
			if _, err = a.db.Exec("INSERT INTO binding VALUES(1,?,?,?,?)", b.URL, b.Name, b.Code, randomID()); err != nil {
				failure(w, 409, "请先解除现有绑定")
				return
			}
			a.status("正在注册")
		} else if r.Method == "DELETE" {
			a.mu.Lock()
			_, err := a.db.Exec("DELETE FROM binding; DELETE FROM outgoing")
			a.pending = nil
			a.confirm = ""
			a.state = "未绑定"
			a.mu.Unlock()
			if err != nil {
				failure(w, 500, "解绑失败")
				return
			}
		} else if r.Method != "GET" {
			http.NotFound(w, r)
			return
		}
		b, _ := a.binding()
		a.mu.Lock()
		defer a.mu.Unlock()
		respond(w, 200, map[string]string{"url": b.URL, "name": b.Name, "state": a.state})
		return
	}
	if token == "" || subtle.ConstantTimeCompare([]byte(token), []byte(s.seat)) != 1 {
		failure(w, 401, "无权访问")
		return
	}
	var input struct {
		Busy   bool
		Info   map[string]string
		Result *receipt
	}
	if decodeBody(w, r, &input) != nil {
		failure(w, 400, "状态无效")
		return
	}
	a.mu.Lock()
	defer a.mu.Unlock()
	a.seen = time.Now().Unix()
	if input.Info != nil {
		a.info = input.Info
	}
	if result := input.Result; result != nil && (result.State == "done" || result.State == "failed" || result.State == "running" && strings.HasPrefix(result.Detail, "试用至 ")) && len(result.Detail) <= 16000 {
		_, err := a.db.Exec("UPDATE receipts SET state=?,detail=? WHERE id=? AND state='running' AND (detail='等待桌面回执' OR detail LIKE '试用至 %')", result.State, result.Detail, result.ID)
		if err != nil {
			failure(w, 500, "无法保存回执")
			return
		}
	}
	var job *task
	if a.pending != nil && !input.Busy {
		if a.pending.Expires > time.Now().Unix() {
			job = a.pending
		}
		a.pending = nil
	}
	respond(w, 200, map[string]any{"job": job, "state": a.state, "confirm": a.confirm})
}

func (a *agent) status(state string) { a.mu.Lock(); a.state = state; a.mu.Unlock() }

func (a *agent) request(b binding, path string, body []byte) (*http.Response, error) {
	method := "GET"
	if body != nil {
		method = "POST"
	}
	req, err := http.NewRequest(method, b.URL+path, bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+b.Token)
	response, err := a.client.Do(req)
	if err != nil {
		return nil, err
	}
	if response.StatusCode != 200 {
		response.Body.Close()
		if response.StatusCode == 403 {
			return nil, denied
		}
		return nil, errors.New("中心暂不可用")
	}
	return response, nil
}

func (a *agent) loop() {
	for {
		err := a.sync()
		if err != nil && !errors.Is(err, denied) {
			a.status("连接失败，正在重试")
		}
		time.Sleep(5 * time.Second)
	}
}

func (a *agent) sync() error {
	b, err := a.binding()
	if errors.Is(err, sql.ErrNoRows) {
		return nil
	}
	if err != nil {
		return err
	}
	beat := heartbeat{Name: b.Name, Code: b.Code}
	if b.Code == "" {
		cfg, err := a.db.load(context.Background())
		if err != nil {
			return err
		}
		beat.Config, err = json.Marshal(cfg)
		if err != nil {
			return err
		}
		a.mu.Lock()
		beat.Info = map[string]string{"版本": a.version}
		if time.Now().Unix()-a.seen < 20 {
			for k, v := range a.info {
				beat.Info[k] = v
			}
		}
		a.mu.Unlock()
		var result receipt
		err = a.db.QueryRow("SELECT id,state,detail FROM receipts JOIN outgoing USING(id) ORDER BY outgoing.rowid LIMIT 1").Scan(&result.ID, &result.State, &result.Detail)
		if err == nil {
			if result.State == "running" && result.Detail == "升级中" {
				if raw, e := os.ReadFile(filepath.Join(a.dir, "upgrade.result")); e == nil {
					result.State = "failed"
					result.Detail = strings.TrimSpace(string(raw))
					if result.Detail == "升级完成" {
						result.State = "done"
					}
					if _, err = a.db.Exec("UPDATE receipts SET state=?,detail=? WHERE id=?", result.State, result.Detail, result.ID); err != nil {
						return err
					}
				}
			}
			beat.Result = &result
		} else if !errors.Is(err, sql.ErrNoRows) {
			return err
		}
	}
	body, err := json.Marshal(beat)
	if err != nil {
		return err
	}
	resp, err := a.request(b, "/api/fleet/pulse", body)
	if errors.Is(err, denied) {
		a.mu.Lock()
		if current, e := a.binding(); e == nil && current.Token == b.Token {
			a.pending = nil
			a.confirm = ""
			a.state = denied.Error()
		}
		a.mu.Unlock()
	}
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	var reply delivery
	if err = json.NewDecoder(io.LimitReader(resp.Body, 256<<10)).Decode(&reply); err != nil {
		return err
	}
	a.mu.Lock()
	current, err := a.binding()
	if err != nil || current.Token != b.Token {
		a.mu.Unlock()
		return nil
	}
	if reply.State == "pending" {
		a.state = "待审批"
		a.mu.Unlock()
		return nil
	}
	a.state = "已连接"
	if b.Code != "" {
		_, err = a.db.Exec("UPDATE binding SET code='' WHERE token=?", b.Token)
		a.mu.Unlock()
		return err
	}
	if beat.Result != nil && (beat.Result.State != "running" || reply.Job == nil || reply.Job.ID != beat.Result.ID) {
		if _, err = a.db.Exec("DELETE FROM outgoing WHERE id=?", beat.Result.ID); err != nil {
			a.mu.Unlock()
			return err
		}
	}
	a.confirm = ""
	if reply.Job != nil && reply.Job.Confirm && reply.Job.Expires > time.Now().Unix() {
		a.confirm = reply.Job.ID
	}
	if reply.Job == nil || reply.Job.Expires <= time.Now().Unix() {
		a.mu.Unlock()
		return nil
	}
	job := *reply.Job
	result, err := a.apply(job)
	if err != nil || result.State != "running" || beat.Result != nil && beat.Result.ID == job.ID {
		a.mu.Unlock()
		return err
	}
	if job.Kind != "upgrade" {
		a.pending = &job
		a.mu.Unlock()
		return nil
	}
	a.mu.Unlock()
	if err = os.Remove(filepath.Join(a.dir, "upgrade.result")); err == nil || os.IsNotExist(err) {
		err = a.stage(b, job)
	}
	if err != nil {
		_, err = a.db.Exec("UPDATE receipts SET state='failed',detail='下载、验签或暂存失败' WHERE id=?", job.ID)
	}
	return err
}

// A task receipt and a configuration write are committed together. External
// operations are claimed before delivery, never replayed after a process crash.
func (a *agent) apply(job task) (receipt, error) {
	result := receipt{job.ID, "running", "等待桌面回执"}
	tx, err := a.db.Begin()
	if err != nil {
		return result, err
	}
	defer tx.Rollback()
	err = tx.QueryRow("SELECT state,detail FROM receipts WHERE id=?", job.ID).Scan(&result.State, &result.Detail)
	if err == nil {
		return result, nil
	}
	if !errors.Is(err, sql.ErrNoRows) {
		return result, err
	}
	switch job.Kind {
	case "config", "policy":
		cfg, err := parseConfig(job.Config)
		if err != nil || cfg.Revision >= maxRevision {
			return result, errors.New("无效的配置")
		}
		cfg.Revision++
		data, err := json.Marshal(cfg)
		if err != nil {
			return result, err
		}
		change, err := tx.Exec("UPDATE settings SET document=?,revision=? WHERE id=1 AND revision=?", data, cfg.Revision, cfg.Revision-1)
		if err != nil {
			return result, err
		}
		if n, _ := change.RowsAffected(); n != 1 {
			result.State = "conflict"
			result.Detail = "本机配置已变更"
		} else {
			result.State = "done"
			result.Detail = "配置已应用"
		}
	case "refresh":
		result.State = "done"
		result.Detail = "已上报当前配置"
	case "upgrade":
		result.Detail = "升级中"
	case "inventory", "wifi", "wifiOff", "ipv4", "display", "sound", "bluetooth", "storage", "printer", "volume", "mute", "unmute", "disconnect", "diagnose", "shutdown", "reboot", "suspend":
	default:
		return result, errors.New("无效任务")
	}
	if _, err = tx.Exec("INSERT INTO receipts VALUES(?,?,?)", job.ID, result.State, result.Detail); err != nil {
		return result, err
	}
	if _, err = tx.Exec("INSERT INTO outgoing VALUES(?)", job.ID); err != nil {
		return result, err
	}
	return result, tx.Commit()
}
