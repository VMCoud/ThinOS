package main

import (
	"database/sql"
	"errors"
)

var forbidden = errors.New("权限不足或目标超出授权范围")

func (p principal) canRead(name string) bool {
	switch name {
	case "users", "audit":
		return p.Role == "root"
	case "plans", "templates", "releases":
		return p.Role == "root" || p.Role == "ops"
	case "history":
		return p.Role != "reader"
	default:
		return true
	}
}

func (p principal) authorize(tx *sql.Tx, c command) error {
	switch p.Role {
	case "root":
		return nil
	case "ops":
		switch c.Action {
		case "user", "deleteUser":
			return forbidden
		}
		return nil
	case "group":
		var query string
		switch c.Action {
		case "queue", "rename", "import":
			if c.Kind == "upgrade" {
				return forbidden
			}
			query = "SELECT team FROM devices WHERE id=? AND state='active'"
		case "cancel", "confirm":
			query = "SELECT team FROM jobs JOIN devices ON device=devices.id WHERE jobs.id=? AND devices.state='active'"
		case "ack":
			query = "SELECT team FROM alerts JOIN devices ON device=devices.id WHERE alerts.id=? AND devices.state='active'"
		default:
			return forbidden
		}
		for _, id := range c.IDs {
			var team string
			if tx.QueryRow(query, id).Scan(&team) != nil || team != p.Team {
				return forbidden
			}
		}
		return nil
	}
	return forbidden
}
