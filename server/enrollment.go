package main

import (
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"time"
)

type heartbeat struct {
	Code, Name string
	Info       map[string]string
	Config     json.RawMessage `json:",omitempty"`
	Result     *receipt
}
type delivery struct {
	ID, State string
	Job       *task
}

var denied = errors.New("注册已失效或设备已撤销")

func digest(data []byte) string {
	h := sha256.Sum256(data)
	return hex.EncodeToString(h[:])
}

func (s *service) pulse(token string, b heartbeat) (delivery, error) {
	var out delivery
	if len(token) != 43 {
		return out, denied
	}
	tx, err := s.db.Begin()
	if err != nil {
		return out, err
	}
	defer tx.Rollback()
	now := time.Now().Unix()
	key := digest([]byte(token))
	var previous sql.NullString
	err = tx.QueryRow("SELECT id,state,config FROM devices WHERE credential=?", key).Scan(&out.ID, &out.State, &previous)
	if errors.Is(err, sql.ErrNoRows) {
		if !validText(b.Name, 64) || len(b.Code) != 43 {
			return out, denied
		}
		res, err := tx.Exec("DELETE FROM invites WHERE hash=? AND expires>?", digest([]byte(b.Code)), now)
		if err != nil {
			return out, err
		}
		if n, _ := res.RowsAffected(); n != 1 {
			return out, denied
		}
		out.ID = randomID()
		out.State = "pending"
		if _, err = tx.Exec("INSERT INTO devices(id,credential,name,state,seen) VALUES(?,?,?,?,?)", out.ID, key, b.Name, out.State, now); err != nil {
			return out, err
		}
		if err = audit(tx, "register", out.ID); err != nil {
			return out, err
		}
	} else if err != nil {
		return out, err
	}
	if out.State == "removed" {
		return out, denied
	}
	if out.State == "pending" {
		if _, err = tx.Exec("UPDATE devices SET seen=? WHERE id=?", now, out.ID); err != nil {
			return out, err
		}
		return out, tx.Commit()
	}
	if len(b.Config) == 0 {
		return out, tx.Commit()
	}
	cfg, err := parseConfig(b.Config)
	if err != nil {
		return out, err
	}
	raw, err := json.Marshal(cfg)
	if err != nil {
		return out, err
	}
	info, err := json.Marshal(b.Info)
	if err != nil || len(info) > 32768 {
		return out, errors.New("设备状态过大")
	}
	if previous.Valid && previous.String != string(raw) {
		if _, err = tx.Exec("INSERT INTO history(device,created,config) VALUES(?,?,?)", out.ID, now, previous.String); err != nil {
			return out, err
		}
	}
	if _, err = tx.Exec("UPDATE devices SET seen=?,info=?,config=? WHERE id=?", now, string(info), string(raw), out.ID); err != nil {
		return out, err
	}
	if err = sampleMetrics(tx, out.ID, now, b.Info); err != nil {
		return out, err
	}
	if err = expire(tx, now); err != nil {
		return out, err
	}
	if r := b.Result; r != nil {
		switch r.State {
		case "done", "failed", "conflict", "running", "unknown":
		default:
			return out, errors.New("任务结果无效")
		}
		if len(r.Detail) > 16384 {
			return out, errors.New("结果过大")
		}
		if _, err = tx.Exec("UPDATE jobs SET state=?,detail=? WHERE id=? AND device=? AND state='running'", r.State, r.Detail, r.ID, out.ID); err != nil {
			return out, err
		}
	}
	var payload string
	err = tx.QueryRow(`SELECT payload FROM jobs WHERE device=? AND state IN ('queued','running') AND due<=? AND kind!='wake'
 ORDER BY state DESC,rowid LIMIT 1`, out.ID, now).Scan(&payload)
	if err == nil {
		if err = json.Unmarshal([]byte(payload), &out.Job); err != nil {
			return out, err
		}
		if out.Job.Kind == "wifi" && out.Job.Release != "" {
			if secret, ok := s.secrets.Load(out.Job.Release); ok {
				out.Job.Password = secret.(string)
			} else {
				return out, errors.New("无线密码已过期")
			}
		}
		if err = tx.QueryRow("SELECT EXISTS(SELECT 1 FROM confirmations WHERE job=?)", out.Job.ID).Scan(&out.Job.Confirm); err != nil {
			return out, err
		}
		if _, err = tx.Exec("UPDATE jobs SET state='running' WHERE id=?", out.Job.ID); err != nil {
			return out, err
		}
	} else if !errors.Is(err, sql.ErrNoRows) {
		return out, err
	}
	return out, tx.Commit()
}
