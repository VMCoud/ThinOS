package main

import (
	"database/sql"
	"encoding/json"
	"math"
	"net/http"
	"strconv"
	"strings"
)

func sampleMetrics(tx *sql.Tx, id string, now int64, info map[string]string) error {
	sample := map[string]float64{}
	for _, key := range []string{"CPU", "内存占用", "系统盘占用", "温度", "下载", "上传"} {
		v, e := strconv.ParseFloat(strings.TrimSuffix(info[key], "%"), 64)
		if e == nil && !math.IsNaN(v) && v >= 0 && v < 1e9 {
			sample[key] = v
		}
	}
	if len(sample) == 0 {
		return nil
	}
	data, err := json.Marshal(sample)
	if err != nil {
		return err
	}
	if _, err = tx.Exec("INSERT OR REPLACE INTO metrics VALUES(?,?,?)", id, now, string(data)); err != nil {
		return err
	}
	for k, threshold := range map[string]float64{"温度": 85, "系统盘占用": 90} {
		if v, ok := sample[k]; ok {
			if err = alert(tx, id, k, v >= threshold, now); err != nil {
				return err
			}
		}
	}
	return nil
}

func (s *service) trends(w http.ResponseWriter, p principal, id string) {
	tx, err := s.db.Begin()
	if err != nil {
		failure(w, 500, "读取失败")
		return
	}
	defer tx.Rollback()
	var team string
	if tx.QueryRow("SELECT team FROM devices WHERE id=? AND state='active'", id).Scan(&team) != nil || p.Role == "group" && team != p.Team {
		failure(w, 403, forbidden.Error())
		return
	}
	data, err := rowsAsMaps(tx, "SELECT at,sample FROM metrics WHERE device=? ORDER BY at DESC LIMIT 720", id)
	if err != nil {
		failure(w, 500, "读取失败")
		return
	}
	tx.Commit()
	respond(w, 200, data)
}
