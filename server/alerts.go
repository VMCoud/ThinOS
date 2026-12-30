package main

import "database/sql"

func alert(tx *sql.Tx, id, kind string, active bool, now int64) error {
	if active {
		_, err := tx.Exec("INSERT OR IGNORE INTO alerts(id,device,kind,started) VALUES(?,?,?,?)", randomID(), id, kind, now)
		return err
	}
	_, err := tx.Exec("UPDATE alerts SET ended=? WHERE device=? AND kind=? AND ended=0", now, id, kind)
	return err
}

func offline(tx *sql.Tx, now int64) error {
	devices, err := rowsAsMaps(tx, "SELECT id,seen FROM devices WHERE state='active'")
	if err != nil {
		return err
	}
	for _, d := range devices {
		if err = alert(tx, d["id"].(string), "离线", now-d["seen"].(int64) > 20, now); err != nil {
			return err
		}
	}
	_, err = tx.Exec("UPDATE alerts SET ended=? WHERE ended=0 AND device IN (SELECT id FROM devices WHERE state='removed')", now)
	return err
}
