package main

import (
	"database/sql"
	"errors"
	"strings"
	"unicode/utf8"
)

type principal struct{ Name, Role, Team string }
type accountReader interface{ QueryRow(string, ...any) *sql.Row }

func lookup(db accountReader, salt string) (principal, error) {
	var p principal
	err := db.QueryRow(`SELECT name,'root','' FROM administrator WHERE salt=?
 UNION ALL SELECT name,role,team FROM users WHERE salt=?`, salt, salt).Scan(&p.Name, &p.Role, &p.Team)
	return p, err
}

func credentials(secret string) (string, []byte, error) {
	if utf8.RuneCountInString(secret) < 8 || len(secret) > 1024 || strings.TrimSpace(secret) == "" {
		return "", nil, errors.New("密码至少 8 个字符，最多 1024 字节，不能全为空白")
	}
	salt := randomID()
	key, err := derive(secret, salt)
	return salt, key, err
}

func updateUser(tx *sql.Tx, c command) error {
	var root string
	if tx.QueryRow("SELECT name FROM administrator").Scan(&root) != nil || c.Name == root || !validText(c.Name, 64) || strings.TrimSpace(c.Name) != c.Name {
		return errors.New("账号无效或为内置管理员")
	}
	if c.Action == "deleteUser" {
		_, err := tx.Exec("DELETE FROM users WHERE name=?", c.Name)
		return err
	}
	switch c.Role {
	case "group":
		if !validText(c.Team, 64) {
			return errors.New("请指定授权分组")
		}
	case "ops", "reader", "root":
		c.Team = ""
	default:
		return errors.New("角色无效")
	}
	salt, key, err := credentials(c.Password)
	if err != nil {
		return err
	}
	_, err = tx.Exec("INSERT OR REPLACE INTO users VALUES(?,?,?,?,?)", c.Name, salt, key, c.Role, c.Team)
	return err
}

func (s *service) rotateUser(name, secret, previous string) error {
	salt, key, err := credentials(secret)
	if err != nil {
		return err
	}
	res, err := s.db.Exec("UPDATE users SET salt=?,verifier=? WHERE name=? AND salt=?", salt, key, name, previous)
	if err != nil {
		return err
	}
	if n, _ := res.RowsAffected(); n != 1 {
		return errConflict
	}
	return nil
}
