package main

import (
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"strings"
)

func decodeBody(w http.ResponseWriter, r *http.Request, v any) error {
	if r.Method != "POST" || strings.Split(r.Header.Get("Content-Type"), ";")[0] != "application/json" {
		return errors.New("请提交 JSON")
	}
	decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, 512<<10))
	decoder.DisallowUnknownFields()
	if decoder.Decode(v) != nil || decoder.Decode(new(any)) != io.EOF {
		return errors.New("请求格式无效")
	}
	return nil
}

func (s *service) manage(w http.ResponseWriter, r *http.Request) {
	path := r.URL.Path
	token := bearer(r)
	if path == "/api/fleet/pulse" {
		var b heartbeat
		if decodeBody(w, r, &b) != nil {
			failure(w, 400, "状态格式无效")
			return
		}
		out, err := s.pulse(token, b)
		if errors.Is(err, denied) {
			failure(w, 403, err.Error())
			return
		}
		if err != nil {
			failure(w, 500, "无法同步终端")
			return
		}
		respond(w, 200, out)
		return
	}
	if path == "/api/fleet/download" && r.Method == "GET" {
		var data []byte
		err := s.db.QueryRow(`SELECT bundle FROM releases WHERE id=? AND EXISTS
    (SELECT 1 FROM devices WHERE credential=? AND state='active')`, r.URL.Query().Get("id"), digest([]byte(token))).Scan(&data)
		if err != nil {
			failure(w, 403, "无法下载")
			return
		}
		w.Header().Set("Content-Type", "application/octet-stream")
		w.Write(data)
		return
	}
	salt := s.sessionSalt(token)
	p, e := lookup(s.db, salt)
	if e != nil || salt == "" {
		failure(w, 401, "请重新登录")
		return
	}
	switch {
	case path == "/api/fleet" && r.Method == "GET":
		data, err := s.snapshot(salt)
		if err != nil {
			failure(w, 500, "读取失败")
			return
		}
		respond(w, 200, data)
	case path == "/api/fleet" && r.Method == "POST":
		var c command
		if err := decodeBody(w, r, &c); err != nil {
			failure(w, 400, err.Error())
			return
		}
		code, err := s.changeAs(c, salt)
		if err != nil {
			if errors.Is(err, forbidden) {
				failure(w, 403, err.Error())
			} else if errors.Is(err, errConflict) {
				failure(w, 409, err.Error())
			} else {
				failure(w, 400, err.Error())
			}
			return
		}
		respond(w, 200, map[string]string{"code": code})
	case path == "/api/fleet/upload" && r.Method == "POST":
		if !p.canRead("releases") {
			failure(w, 403, forbidden.Error())
			return
		}
		s.upload(w, r, p.Name)
	case path == "/api/fleet/export" && r.Method == "GET":
		s.export(w, p, r)
	case path == "/api/fleet/metrics" && r.Method == "GET":
		s.trends(w, p, r.URL.Query().Get("id"))
	case path == "/api/fleet/backup" && r.Method == "POST":
		// Consume small POST bodies before replying on a closing TLS connection.
		if _, err := io.Copy(io.Discard, http.MaxBytesReader(w, r.Body, 4096)); err != nil {
			failure(w, 400, "备份请求无效")
			return
		}
		if p.Role != "root" {
			failure(w, 403, forbidden.Error())
			return
		}
		s.backup(w, p.Name)
	default:
		http.NotFound(w, r)
	}
}
