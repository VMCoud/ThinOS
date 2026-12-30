package main

import (
	"crypto/pbkdf2"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"database/sql"
	"encoding/base64"
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net/http"
	"strings"
	"sync"
	"time"
	"unicode"
	"unicode/utf8"
)

type session struct {
	salt    string
	expires time.Time
}

type authentication struct {
	mu       sync.Mutex
	sessions map[string]session

	// One local administrator. Limit both CPU spent hashing and failed attempts.
	verify       sync.Mutex
	failures     int
	blockedUntil time.Time
}

func randomID() string {
	var b [32]byte
	rand.Read(b[:])
	return base64.RawURLEncoding.EncodeToString(b[:])
}

func derive(secret, salt string) ([]byte, error) {
	return pbkdf2.Key(sha256.New, secret, []byte(salt), 600000, 32)
}

func (db *store) setAdmin(name, secret, previousSalt string) error {
	if name == "" || len(name) > 128 || strings.TrimSpace(name) != name || strings.IndexFunc(name, unicode.IsControl) >= 0 {
		return errors.New("用户名需为 1–128 字节，且不能包含控制字符或首尾空格")
	}
	if utf8.RuneCountInString(secret) < 8 || len(secret) > 1024 || strings.TrimSpace(secret) == "" {
		return errors.New("密码至少 8 个字符，最多 1024 字节，不能全为空白")
	}
	salt := randomID()
	key, err := derive(secret, salt)
	if err != nil {
		return err
	}
	if previousSalt == "" {
		_, err = db.Exec("INSERT OR REPLACE INTO administrator(id,name,salt,verifier) VALUES(1,?,?,?)", name, salt, key)
		return err
	}
	result, err := db.Exec("UPDATE administrator SET salt=?,verifier=? WHERE id=1 AND salt=?", salt, key, previousSalt)
	if err != nil {
		return err
	}
	if n, err := result.RowsAffected(); err != nil || n != 1 {
		return errors.New("凭据已更新，请重新登录")
	}
	return nil
}

func readFields(reader io.Reader, fields map[string]any) error {
	data, err := io.ReadAll(io.LimitReader(reader, 16385))
	if err != nil || len(data) > 16384 || !utf8.Valid(data) || !json.Valid(data) || object(data, fields) != nil {
		return errors.New("账号请求格式无效")
	}
	return nil
}

func (s *service) issue(salt string) string {
	s.auth.mu.Lock()
	defer s.auth.mu.Unlock()
	if s.auth.sessions == nil {
		s.auth.sessions = make(map[string]session)
	}
	now := time.Now()
	var oldest string
	for id, item := range s.auth.sessions {
		if !now.Before(item.expires) || (s.fleet == "" && item.salt != salt) {
			delete(s.auth.sessions, id)
		} else if oldest == "" || item.expires.Before(s.auth.sessions[oldest].expires) {
			oldest = id
		}
	}
	if len(s.auth.sessions) >= 32 {
		delete(s.auth.sessions, oldest)
	}
	token := randomID()
	s.auth.sessions[token] = session{salt, now.Add(8 * time.Hour)}
	return token
}

func bearer(r *http.Request) string {
	values := r.Header.Values("Authorization")
	if len(values) != 1 || !strings.HasPrefix(values[0], "Bearer ") {
		return ""
	}
	return strings.TrimPrefix(values[0], "Bearer ")
}

func (s *service) sessionSalt(token string) string {
	s.auth.mu.Lock()
	item, ok := s.auth.sessions[token]
	s.auth.mu.Unlock()
	if !ok || !time.Now().Before(item.expires) {
		return ""
	}
	return item.salt
}

func (s *service) validSession(token string) bool {
	current := s.sessionSalt(token)
	if current == "" {
		return false
	}
	if s.fleet != "" {
		_, err := lookup(s.db, current)
		return err == nil
	}
	// A local reset rotates the salt even if the daemon remains running.
	var salt string
	return s.db.QueryRow("SELECT salt FROM administrator WHERE id=1").Scan(&salt) == nil && current == salt
}

func (s *service) account(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		w.Header().Set("Allow", "POST")
		failure(w, 405, "请使用 POST")
		return
	}
	token := bearer(r)
	if r.URL.Path == "/api/logout" {
		s.auth.mu.Lock()
		delete(s.auth.sessions, token)
		s.auth.mu.Unlock()
		respond(w, 200, struct{}{})
		return
	}
	mt, _, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
	if err != nil || len(r.Header.Values("Content-Type")) != 1 || mt != "application/json" {
		failure(w, 415, "请提交 JSON")
		return
	}
	change := r.URL.Path == "/api/password"
	var username, secret, next string
	fields := map[string]any{"password": &secret}
	if change {
		fields["newPassword"] = &next
	} else {
		fields["username"] = &username
	}
	if readFields(r.Body, fields) != nil {
		failure(w, 400, "请检查提交的账号信息")
		return
	}
	if !s.auth.verify.TryLock() {
		failure(w, 429, "正在验证凭据，请稍后重试")
		return
	}
	defer s.auth.verify.Unlock()
	var name, salt string
	var key []byte
	err = s.db.QueryRow("SELECT name,salt,verifier FROM administrator WHERE id=1").Scan(&name, &salt, &key)
	if errors.Is(err, sql.ErrNoRows) {
		failure(w, 503, "管理员尚未初始化，请在设备维护终端运行 deploy/admin.py")
		return
	}
	if err != nil {
		failure(w, 500, "无法读取管理员账号")
		return
	}
	extra := false
	if s.fleet != "" {
		if change {
			p, e := lookup(s.db, s.sessionSalt(token))
			if e != nil {
				failure(w, 401, "请重新登录")
				return
			}
			username = p.Name
		}
		if username != name {
			var account, otherSalt string
			var verifier []byte
			e := s.db.QueryRow("SELECT name,salt,verifier FROM users WHERE name=?", username).Scan(&account, &otherSalt, &verifier)
			if e == nil {
				name, salt, key, extra = account, otherSalt, verifier, true
			}
		}
	}
	if change {
		if !s.validSession(token) || s.sessionSalt(token) != salt {
			failure(w, 401, "登录已失效，请重新登录")
			return
		}
		username = name
	}
	if time.Now().Before(s.auth.blockedUntil) {
		failure(w, 429, "尝试次数过多，请 30 秒后重试")
		return
	}
	candidate, err := derive(secret, salt)
	if err != nil || subtle.ConstantTimeCompare(candidate, key) != 1 || username != name {
		s.auth.failures++
		if s.auth.failures >= 5 {
			s.auth.blockedUntil = time.Now().Add(30 * time.Second)
			s.auth.failures = 0
		}
		if change {
			failure(w, 400, "当前密码错误")
		} else {
			failure(w, 401, "用户名或密码错误")
		}
		return
	}
	s.auth.failures = 0
	if change {
		if next == secret {
			failure(w, 400, "新密码必须与当前密码不同")
			return
		}
		rotate := s.db.setAdmin
		if extra {
			rotate = s.rotateUser
		}
		if err := rotate(name, next, salt); err != nil {
			failure(w, 400, "修改失败，请使用至少 8 个字符且不超过 1024 字节的非空白密码")
			return
		}
		respond(w, 200, struct{}{})
		return
	}
	config, err := s.db.load(r.Context())
	if err != nil {
		failure(w, 500, "配置读取失败")
		return
	}
	w.Header().Set("X-ThinOS-Role", "admin")
	respond(w, 200, map[string]any{"session": s.issue(salt), "config": config})
}
