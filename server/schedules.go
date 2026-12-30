package main

import (
	"database/sql"
	"errors"
	"log"
	"time"
)

func nextDay(t time.Time, days int) int64 {
	if days == 0 {
		return 0
	}
	for i := 0; i < 7; i++ {
		if days&(1<<t.Weekday()) != 0 {
			return t.Unix()
		}
		t = t.AddDate(0, 0, 1)
	}
	return 0
}

func plan(tx *sql.Tx, c command) error {
	if c.Action == "stopPlan" {
		if _, err := tx.Exec("UPDATE jobs SET state='cancelled' WHERE state='queued' AND id IN (SELECT job FROM attempts WHERE plan=?)", c.Name); err != nil {
			return err
		}
		_, err := tx.Exec("DELETE FROM plans WHERE id=?", c.Name)
		return err
	}
	switch c.Kind {
	case "wake", "shutdown", "reboot", "refresh", "diagnose", "mute", "unmute":
	default:
		return errors.New("不支持的计划操作")
	}
	if c.Next <= time.Now().Unix() || c.Next > time.Now().AddDate(10, 0, 0).Unix() || c.Days < 0 || c.Days > 127 || c.Retries < 0 || c.Retries > 3 || c.Team != "" && !validText(c.Team, 64) {
		return errors.New("计划参数无效，请选择未来时间")
	}
	if c.Days != 0 {
		c.Next = nextDay(time.Unix(c.Next, 0).UTC(), c.Days)
	}
	_, err := tx.Exec("INSERT INTO plans VALUES(?,?,?,?,?,?,?)", randomID(), c.Team, c.Kind, c.Next, c.Days, c.Catchup, c.Retries)
	return err
}

func runPlans(tx *sql.Tx, now int64) error {
	plans, err := rowsAsMaps(tx, "SELECT * FROM plans WHERE next>0 AND next<=?", now)
	if err != nil {
		return err
	}
	for _, p := range plans {
		id := p["id"].(string)
		due := p["next"].(int64)
		days := int(p["days"].(int64))
		next := int64(0)
		if days > 0 {
			t := time.Unix(due, 0).UTC()
			t = t.AddDate(0, 0, int((now-due)/86400))
			for days&(1<<t.Weekday()) == 0 {
				t = t.AddDate(0, 0, -1)
			}
			due = t.Unix()
			next = nextDay(time.Unix(due+86400, 0).UTC(), days)
		}
		if _, err = tx.Exec("UPDATE plans SET next=? WHERE id=?", next, id); err != nil {
			return err
		}
		catchup := p["catchup"].(int64) == 1
		ttl := int64(60)
		if catchup {
			ttl = 86400
		}
		ttl -= now - due
		if ttl < 1 {
			if err = audit(tx, "skip", id); err != nil {
				return err
			}
			continue
		}
		devices, err := rowsAsMaps(tx, "SELECT id,seen FROM devices WHERE team=? AND state='active'", p["team"])
		if err != nil {
			return err
		}
		for _, d := range devices {
			kind := p["kind"].(string)
			if !catchup && kind != "wake" && now-d["seen"].(int64) > 20 {
				if err = audit(tx, "skip", d["id"].(string)); err != nil {
					return err
				}
				continue
			}
			c := command{Kind: kind, plan: id, TTL: int(ttl), Retries: int(p["retries"].(int64))}
			if err = enqueue(tx, c, d["id"].(string), 0); err != nil {
				return err
			}
		}
		if err = audit(tx, "runPlan", id); err != nil {
			return err
		}
	}
	failures, err := rowsAsMaps(tx, `SELECT job,device,jobs.kind,plan,attempts.retries FROM attempts JOIN jobs ON job=jobs.id
 JOIN plans ON plans.id=plan JOIN devices ON devices.id=device
 WHERE jobs.state='failed' AND attempts.retries>0 AND jobs.due<=? AND jobs.expires>? AND devices.state='active' AND devices.team=plans.team`, now-30, now)
	if err != nil {
		return err
	}
	for _, f := range failures {
		c := command{Kind: f["kind"].(string), plan: f["plan"].(string), Retries: int(f["retries"].(int64)) - 1, TTL: 60}
		if _, err = tx.Exec("UPDATE attempts SET retries=0 WHERE job=?", f["job"]); err != nil {
			return err
		}
		if err = enqueue(tx, c, f["device"].(string), 0); err != nil {
			return err
		}
	}
	return nil
}

func (s *service) tick(now int64) error {
	tx, err := s.db.Begin()
	if err != nil {
		return err
	}
	defer tx.Rollback()
	for _, fn := range []func(*sql.Tx, int64) error{expire, offline, runPlans} {
		if err = fn(tx, now); err != nil {
			return err
		}
	}
	if _, err = tx.Exec("DELETE FROM metrics WHERE at<?", now-3600); err != nil {
		return err
	}
	jobs, err := rowsAsMaps(tx, "SELECT id,device FROM jobs WHERE kind='wake' AND state='queued' AND due<=?", now)
	if err != nil {
		return err
	}
	for _, j := range jobs {
		mac, e := deviceMAC(tx, j["device"].(string))
		if e == nil {
			e = wake(mac)
		}
		state, detail := "done", "已发送局域网唤醒包"
		if e != nil {
			state, detail = "failed", "网卡地址无效或广播失败"
		}
		if _, err = tx.Exec("UPDATE jobs SET state=?,detail=? WHERE id=?", state, detail, j["id"]); err != nil {
			return err
		}
	}
	return tx.Commit()
}

func (s *service) maintain() {
	for range time.Tick(5 * time.Second) {
		if err := s.tick(time.Now().Unix()); err != nil {
			log.Print("计划检查失败：", err)
		}
	}
}
