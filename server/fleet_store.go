package main

import (
	"database/sql"
	"encoding/json"
	"time"
)

func initFleet(db *store) error {
	_, err := db.Exec(`
 CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY,salt TEXT UNIQUE,verifier BLOB,role TEXT,team TEXT);
 CREATE TABLE IF NOT EXISTS actors(id INTEGER PRIMARY KEY,name TEXT);
 CREATE TABLE IF NOT EXISTS metrics(device TEXT,at INTEGER,sample TEXT,PRIMARY KEY(device,at));
 CREATE TABLE IF NOT EXISTS alerts(id TEXT PRIMARY KEY,device TEXT,kind TEXT,started INTEGER,ack TEXT DEFAULT '',ended INTEGER DEFAULT 0);
 CREATE UNIQUE INDEX IF NOT EXISTS open_alert ON alerts(device,kind) WHERE ended=0;
 CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY,team TEXT,kind TEXT,next INTEGER,days INTEGER,catchup INTEGER,retries INTEGER);
 CREATE TABLE IF NOT EXISTS attempts(job TEXT PRIMARY KEY,plan TEXT,retries INTEGER);
 CREATE TABLE IF NOT EXISTS confirmations(job TEXT PRIMARY KEY);
 CREATE TABLE IF NOT EXISTS invites(hash TEXT PRIMARY KEY, expires INTEGER NOT NULL);
 CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY, credential TEXT UNIQUE, name TEXT, team TEXT DEFAULT '',
 state TEXT, seen INTEGER, info TEXT DEFAULT '{}', config TEXT);
 CREATE TABLE IF NOT EXISTS templates(id INTEGER PRIMARY KEY, name TEXT, created INTEGER, config TEXT);
 CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, device TEXT, created INTEGER, config TEXT);
 CREATE TABLE IF NOT EXISTS releases(id TEXT PRIMARY KEY, name TEXT UNIQUE, created INTEGER, bundle BLOB);
 CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, device TEXT, kind TEXT, payload TEXT,
 created INTEGER, due INTEGER, expires INTEGER, state TEXT, detail TEXT DEFAULT '');
 CREATE INDEX IF NOT EXISTS queue ON jobs(device,state,due);
 CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, at INTEGER, action TEXT, target TEXT);
 CREATE TABLE IF NOT EXISTS outgoing(id TEXT PRIMARY KEY);
 CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, state TEXT NOT NULL, detail TEXT NOT NULL);
 `)
	return err
}

func rowsAsMaps(tx *sql.Tx, query string, args ...any) ([]map[string]any, error) {
	rows, err := tx.Query(query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	names, err := rows.Columns()
	if err != nil {
		return nil, err
	}
	result := []map[string]any{}
	for rows.Next() {
		values := make([]any, len(names))
		ptrs := make([]any, len(names))
		for i := range values {
			ptrs[i] = &values[i]
		}
		if err := rows.Scan(ptrs...); err != nil {
			return nil, err
		}
		row := map[string]any{}
		for i, name := range names {
			value := values[i]
			if (name == "config" || name == "info" || name == "sample") && value != nil {
				value = json.RawMessage(value.(string))
			}
			row[name] = value
		}
		result = append(result, row)
	}
	return result, rows.Err()
}

func (s *service) snapshot(salt string) (map[string]any, error) {
	tx, err := s.db.Begin()
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()
	now := time.Now().Unix()
	if err = expire(tx, now); err != nil {
		return nil, err
	}
	p, err := lookup(tx, salt)
	if err != nil {
		return nil, forbidden
	}
	result := map[string]any{"now": now, "host": s.fleet, "me": p}
	for name, q := range map[string]string{
		"devices":   "SELECT id,name,team,state,seen,info,config FROM devices WHERE state!='removed' ORDER BY name",
		"templates": "SELECT * FROM templates ORDER BY id DESC",
		"history":   "SELECT * FROM history ORDER BY id DESC LIMIT 100",
		"jobs":      "SELECT j.id,j.device,d.name,j.kind,(SELECT plan FROM attempts WHERE job=j.id) AS plan,j.created,j.due,j.expires,j.state,j.detail FROM jobs j JOIN devices d ON j.device=d.id ORDER BY j.rowid DESC LIMIT 500",
		"audit":     "SELECT audit.*,coalesce(actors.name,'系统') AS actor FROM audit LEFT JOIN actors USING(id) ORDER BY id DESC LIMIT 300",
		"users":     "SELECT name,role,team FROM users ORDER BY name",
		"plans":     "SELECT * FROM plans ORDER BY next DESC",
		"alerts":    "SELECT * FROM alerts ORDER BY ended=0 DESC,started DESC LIMIT 500",
		"releases":  "SELECT id,name,created FROM releases ORDER BY created DESC",
	} {
		if !p.canRead(name) {
			result[name] = []any{}
			continue
		}
		var args []any
		if p.Role == "group" {
			clause := "device IN (SELECT id FROM devices WHERE state='active' AND team=?)"
			if name == "devices" {
				clause = "state='active' AND team=?"
			}
			q = "SELECT * FROM (" + q + ") WHERE " + clause
			args = append(args, p.Team)
		}
		data, err := rowsAsMaps(tx, q, args...)
		if err != nil {
			return nil, err
		}
		result[name] = data
	}
	return result, tx.Commit()
}
