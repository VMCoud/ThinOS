package main

import (
	"io"
	"net/http"
	"os"
	"path/filepath"
)

func (s *service) backup(w http.ResponseWriter, actor string) {
	temp, err := os.MkdirTemp(s.dir, ".backup-")
	if err != nil {
		failure(w, 500, "备份目录不可用")
		return
	}
	defer os.RemoveAll(temp)
	name := filepath.Join(temp, "fleet.db")
	if _, err = s.db.Exec("VACUUM INTO ?", name); err != nil {
		failure(w, 500, "数据库备份失败")
		return
	}
	file, err := os.Open(name)
	if err != nil {
		failure(w, 500, "无法读取备份")
		return
	}
	defer file.Close()
	tx, err := s.db.Begin()
	if err != nil {
		failure(w, 500, "记录失败")
		return
	}
	defer tx.Rollback()
	if audit(tx, "backup", "", actor) != nil || tx.Commit() != nil {
		failure(w, 500, "记录失败")
		return
	}
	w.Header().Set("Content-Type", "application/octet-stream")
	w.Header().Set("Content-Disposition", "attachment; filename=fleet.db")
	io.Copy(w, file)
}
