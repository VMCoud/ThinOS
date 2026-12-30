package main

import (
	"encoding/csv"
	"fmt"
	"net/http"
	"strings"
	"time"
)

func csvCell(v any) string {
	if v == nil {
		return ""
	}
	t := fmt.Sprint(v)
	if strings.HasPrefix(t, "\t") || strings.HasPrefix(t, "\r") || strings.HasPrefix(t, "\n") || strings.ContainsAny(first(strings.TrimSpace(t)), "=+-@") {
		return "'" + t
	}
	return t
}

func first(s string) string {
	if s == "" {
		return ""
	}
	return s[:1]
}

func (s *service) export(w http.ResponseWriter, p principal, r *http.Request) {
	kind := r.URL.Query().Get("kind")
	filter := strings.ToLower(r.URL.Query().Get("q"))
	var args []any
	q := `SELECT name,team,state,datetime(seen,'unixepoch'),json_extract(info,'$.IP'),json_extract(info,'$.MAC'),json_extract(info,'$.版本'),id FROM devices WHERE state!='removed'`
	header := []string{"名称", "分组", "状态", "最后心跳 UTC", "IP", "MAC", "版本", "设备 ID"}
	if kind == "audit" {
		if p.Role != "root" {
			failure(w, 403, forbidden.Error())
			return
		}
		q = "SELECT datetime(at,'unixepoch'),coalesce(actors.name,'系统'),action,target FROM audit LEFT JOIN actors USING(id) ORDER BY id DESC"
		header = []string{"时间 UTC", "操作人", "操作", "目标"}
	} else if p.Role == "group" {
		q += " AND team=?"
		args = append(args, p.Team)
	}
	rows, err := s.db.Query(q, args...)
	if err != nil {
		failure(w, 500, "导出失败")
		return
	}
	defer rows.Close()
	w.Header().Set("Content-Type", "text/csv; charset=utf-8")
	w.Header().Set("Content-Disposition", "attachment; filename=thinos-"+time.Now().Format("20060102")+".csv")
	w.Write([]byte{239, 187, 191})
	out := csv.NewWriter(w)
	defer out.Flush()
	out.Write(header)
	for rows.Next() {
		values := make([]any, len(header))
		ptr := make([]any, len(header))
		for i := range values {
			ptr[i] = &values[i]
		}
		if rows.Scan(ptr...) != nil {
			return
		}
		record := make([]string, len(header))
		for i, v := range values {
			record[i] = csvCell(v)
		}
		if strings.Contains(strings.ToLower(strings.Join(record, " ")), filter) {
			if out.Write(record) != nil {
				return
			}
		}
	}
}
