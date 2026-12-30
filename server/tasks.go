package main

import (
	"database/sql"
	"encoding/json"
	"errors"
	"strings"
	"time"
)

type command struct {
	Action, Name, Kind, Release string
	Role, Team, Password        string
	Params                      map[string]string
	Configs                     map[string]json.RawMessage
	Next                        int64
	Days, Retries               int
	Catchup                     bool
	actor                       string
	plan                        string
	IDs                         []string
	Value, Batch, Interval, TTL int
	Config                      json.RawMessage
	Revisions                   map[string]int64
}
type task struct {
	ID, Kind, Release string
	Params            map[string]string
	Password          string
	Confirm           bool
	Value             int
	Expires           int64
	Config            json.RawMessage
}
type receipt struct{ ID, State, Detail string }

func expire(tx *sql.Tx, now int64) error {
	_, err := tx.Exec("UPDATE jobs SET state=CASE state WHEN 'running' THEN 'unknown' ELSE 'expired' END WHERE expires<=? AND state IN ('running','queued')", now)
	return err
}

func (s *service) change(c command) (string, error) { return s.changeAs(c, "") }
func (s *service) changeAs(c command, salt string) (string, error) {
	tx, err := s.db.Begin()
	if err != nil {
		return "", err
	}
	defer tx.Rollback()
	p := principal{Name: "系统", Role: "root"}
	if salt != "" {
		p, err = lookup(tx, salt)
		if err != nil {
			return "", forbidden
		}
	}
	if err = p.authorize(tx, c); err != nil {
		return "", err
	}
	c.actor = p.Name
	var code string
	target := c.Name
	action := c.Action
	switch c.Action {
	case "user", "deleteUser":
		err = updateUser(tx, c)
	case "plan", "stopPlan":
		err = plan(tx, c)
		target = c.Team + c.Name
	case "invite":
		code = randomID()
		_, err = tx.Exec("INSERT INTO invites VALUES(?,?)", digest([]byte(code)), time.Now().Unix()+900)
		target = ""
	case "template":
		err = template(tx, c)
	default:
		if len(c.IDs) == 0 || len(c.IDs) > 500 {
			return "", errors.New("请选择 1–500 台设备或任务")
		}
		if c.Action == "queue" && c.Kind == "wifi" {
			if len(c.IDs) != 1 || len(c.Password) > 256 || strings.ContainsAny(c.Password, "\r\n\x00") {
				return "", errors.New("无线参数无效")
			}
			c.TTL = 90
			if c.Password != "" {
				ref := randomID()
				s.secrets.Store(ref, c.Password)
				time.AfterFunc(2*time.Minute, func() { s.secrets.Delete(ref) })
				c.Release = ref
			} else {
				c.Release = ""
			}
		}
		if c.Action == "queue" {
			action = c.Kind
		}
		target = strings.Join(c.IDs, ",")
		seen := map[string]bool{}
		for i, id := range c.IDs {
			if seen[id] || len(id) != 43 {
				return "", errors.New("重复或无效的目标")
			}
			seen[id] = true
			if err = mutate(tx, c, id, i); err != nil {
				return "", err
			}
		}
	}
	if err != nil {
		return "", err
	}
	if err = audit(tx, action, target, p.Name); err != nil {
		return "", err
	}
	return code, tx.Commit()
}

func mutate(tx *sql.Tx, c command, id string, index int) error {
	var res sql.Result
	var err error
	switch c.Action {
	case "confirm":
		res, err = tx.Exec("INSERT OR IGNORE INTO confirmations SELECT id FROM jobs WHERE id=? AND state='running' AND detail LIKE '试用至 %' AND expires>?", id, time.Now().Unix())
	case "ack":
		res, err = tx.Exec("UPDATE alerts SET ack=? WHERE id=? AND ended=0 AND ack=''", c.actor, id)
	case "import":
		c.Config = c.Configs[id]
		c.Kind = "config"
		return enqueue(tx, c, id, index)
	case "approve":
		res, err = tx.Exec("UPDATE devices SET state='active' WHERE id=? AND state='pending'", id)
	case "group", "rename":
		if c.Name != "" && !validText(c.Name, 64) || c.Action == "rename" && c.Name == "" {
			return errors.New("名称无效")
		}
		col := "team"
		if c.Action == "rename" {
			col = "name"
		}
		res, err = tx.Exec("UPDATE devices SET "+col+"=? WHERE id=? AND state='active'", c.Name, id)
	case "remove":
		if _, err = tx.Exec("UPDATE jobs SET state='cancelled' WHERE device=? AND state='queued'", id); err != nil {
			return err
		}
		res, err = tx.Exec("UPDATE devices SET state='removed',config=NULL,info='{}' WHERE id=? AND state!='removed'", id)
	case "cancel":
		res, err = tx.Exec("UPDATE jobs SET state='cancelled' WHERE id=? AND state='queued'", id)
	case "queue":
		return enqueue(tx, c, id, index)
	default:
		return errors.New("不支持的操作")
	}
	if err != nil {
		return err
	}
	if n, _ := res.RowsAffected(); n != 1 {
		return errors.New("目标状态已变化，请刷新")
	}
	return nil
}

func enqueue(tx *sql.Tx, c command, id string, index int) error {
	var current sql.NullString
	if err := tx.QueryRow("SELECT config FROM devices WHERE id=? AND state='active'", id).Scan(&current); err != nil {
		return errors.New("设备尚未批准")
	}
	if c.TTL == 0 {
		c.TTL = 3600
	}
	if (c.TTL < 60 && c.plan == "") || c.TTL > 604800 || c.Batch < 0 || c.Interval < 0 || c.Interval > 86400 {
		return errors.New("任务时间范围无效")
	}
	now := time.Now().Unix()
	due := now
	if c.Batch > 0 {
		due += int64(index / c.Batch * c.Interval)
	}
	job := task{ID: randomID(), Kind: c.Kind, Value: c.Value, Expires: due + int64(c.TTL)}
	switch c.Kind {
	case "inventory", "wifi", "wifiOff", "ipv4", "display", "sound", "bluetooth", "storage", "printer":
		if err := validateControl(c); err != nil {
			return err
		}
		job.Params = c.Params
		if c.Kind == "wifi" {
			job.Release = c.Release
		}
	case "wake":
		if c.plan == "" {
			if _, err := deviceMAC(tx, id); err != nil {
				return err
			}
		}
	case "config", "policy":
		if !current.Valid {
			return errors.New("等待终端首次配置同步")
		}
		cfg, err := parseConfig([]byte(current.String))
		if err != nil || c.Revisions[id] != cfg.Revision {
			return errConflict
		}
		job.Config, err = targetConfig(c, current.String)
		if err != nil {
			return err
		}
	case "upgrade":
		if tx.QueryRow("SELECT id FROM releases WHERE id=?", c.Release).Scan(&job.Release) != nil {
			return errors.New("升级包不存在")
		}
	case "volume":
		if c.Value < 0 || c.Value > 100 {
			return errors.New("音量范围 0–100")
		}
	case "mute", "unmute", "reboot", "shutdown", "suspend", "disconnect", "diagnose", "refresh":
	default:
		return errors.New("不支持的任务")
	}
	data, err := json.Marshal(job)
	if err != nil {
		return err
	}
	_, err = tx.Exec("INSERT INTO jobs(id,device,kind,payload,created,due,expires,state) VALUES(?,?,?,?,?,?,?,'queued')", job.ID, id, c.Kind, string(data), now, due, job.Expires)
	if err == nil && c.plan != "" {
		_, err = tx.Exec("INSERT INTO attempts VALUES(?,?,?)", job.ID, c.plan, c.Retries)
	}
	return err
}
