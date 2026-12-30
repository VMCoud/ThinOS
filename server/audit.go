package main

import (
	"database/sql"
	"time"
)

// Keep secrets and payloads out of the audit trail.
func audit(tx *sql.Tx, action, target string, actor ...string) error {
	res, err := tx.Exec("INSERT INTO audit(at,action,target) VALUES(?,?,?)", time.Now().Unix(), action, target)
	if err == nil && len(actor) > 0 {
		id, _ := res.LastInsertId()
		_, err = tx.Exec("INSERT INTO actors VALUES(?,?)", id, actor[0])
	}
	return err
}
