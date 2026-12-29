package main

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"net/url"
	"path/filepath"

	_ "modernc.org/sqlite"
)

type store struct{ *sql.DB }

func openStore(filename string) (*store, error) {
	// Apply the lock wait on every connection, including replacements. A
	// competing writer can then finish before the revision check runs.
	path, err := filepath.Abs(filename)
	if err != nil {
		return nil, err
	}
	path = filepath.ToSlash(path)
	if path[0] != '/' {
		path = "/" + path // Windows drive letter
	}
	u := url.URL{Scheme: "file", Path: path}
	db, err := sql.Open("sqlite", u.String()+"?_pragma=busy_timeout(3000)&_pragma=synchronous(FULL)&_txlock=immediate")
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(1)
	err = initSettings(db)
	if err == nil {
		_, err = db.Exec("CREATE TABLE IF NOT EXISTS administrator (id INTEGER PRIMARY KEY CHECK(id=1), name TEXT NOT NULL, salt TEXT NOT NULL, verifier BLOB NOT NULL)")
	}
	s := &store{db}
	if err == nil {
		_, err = s.load(context.Background())
	}
	if err != nil {
		db.Close()
		return nil, err
	}
	return s, nil
}

// BEGIN IMMEDIATE serializes first starts. Create the table and its only row
// together; a missing row in an existing table must never reset the revision.
func initSettings(db *sql.DB) error {
	tx, err := db.Begin()
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var exists bool
	if err := tx.QueryRow("SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE type='table' AND name='settings')").Scan(&exists); err != nil {
		return err
	}
	if !exists {
		initial, err := json.Marshal(Config{Revision: 1, Delay: 5, Profiles: []Profile{}})
		if err != nil {
			return err
		}
		if _, err := tx.Exec("CREATE TABLE settings (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, document BLOB NOT NULL)"); err != nil {
			return err
		}
		if _, err := tx.Exec("INSERT INTO settings (id,revision,document) VALUES(1,1,?)", initial); err != nil {
			return err
		}
	}
	return tx.Commit()
}

func (s *store) load(ctx context.Context) (Config, error) {
	var rev int64
	var data []byte
	if err := s.QueryRowContext(ctx, "SELECT revision,document FROM settings WHERE id=1").Scan(&rev, &data); err != nil {
		return Config{}, err
	}
	c, err := parseConfig(data)
	if err == nil && rev != c.Revision {
		err = errors.New("存储版本与内容不一致")
	}
	return c, err
}

var errConflict = errors.New("配置已被其他设备修改，请刷新后重试")

func (s *store) save(ctx context.Context, c Config) (Config, error) {
	// Optimistic concurrency in one atomic statement, including across processes.
	if c.Revision >= maxRevision {
		current, err := s.load(ctx)
		if err != nil {
			return Config{}, err
		}
		if current.Revision != c.Revision {
			return Config{}, errConflict
		}
		return Config{}, errors.New("配置版本已达上限")
	}
	prev := c.Revision
	c.Revision++
	data, err := json.Marshal(c)
	if err != nil {
		return Config{}, err
	}
	result, err := s.ExecContext(ctx, "UPDATE settings SET revision=?, document=? WHERE id=1 AND revision=?", c.Revision, data, prev)
	if err != nil {
		return Config{}, err
	}
	n, err := result.RowsAffected()
	if err == nil && n != 1 {
		current, err := s.load(ctx)
		if err != nil {
			return Config{}, err
		}
		if current.Revision == prev {
			return Config{}, errors.New("配置未写入")
		}
		return Config{}, errConflict
	}
	return c, err
}
