package main

import (
	"database/sql"
	"encoding/json"
	"errors"
	"time"
)

func template(tx *sql.Tx, c command) error {
	if !validText(c.Name, 64) {
		return errors.New("请填写模板名称")
	}
	cfg, err := parseConfig(c.Config)
	if err != nil {
		return err
	}
	data, err := json.Marshal(cfg)
	if err != nil {
		return err
	}
	_, err = tx.Exec("INSERT INTO templates(name,created,config) VALUES(?,?,?)", c.Name, time.Now().Unix(), string(data))
	return err
}

func targetConfig(c command, current string) (json.RawMessage, error) {
	base, err := parseConfig([]byte(current))
	if err != nil {
		return nil, err
	}
	desired, err := parseConfig(c.Config)
	if err != nil {
		return nil, err
	}
	if c.Kind == "policy" {
		if desired.DevicePolicy == nil && desired.SecurityPolicy == nil {
			return nil, errors.New("请选择权限策略")
		}
		if desired.DevicePolicy != nil {
			base.DevicePolicy = desired.DevicePolicy
		}
		if desired.SecurityPolicy != nil {
			base.SecurityPolicy = desired.SecurityPolicy
		}
		desired = base
	}
	desired.Revision = base.Revision
	return json.Marshal(desired)
}
