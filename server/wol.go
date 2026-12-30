package main

import (
	"bytes"
	"database/sql"
	"encoding/json"
	"errors"
	"net"
	"strings"
	"time"
)

func deviceMAC(tx *sql.Tx, id string) (net.HardwareAddr, error) {
	var raw string
	if err := tx.QueryRow("SELECT info FROM devices WHERE id=? AND state='active'", id).Scan(&raw); err != nil {
		return nil, err
	}
	var info map[string]string
	if err := json.Unmarshal([]byte(raw), &info); err != nil {
		return nil, err
	}
	for _, field := range strings.Fields(info["唤醒地址"] + " " + info["MAC"]) {
		mac, err := net.ParseMAC(field)
		if err == nil && len(mac) == 6 && mac[0]&1 == 0 && !bytes.Equal(mac, make([]byte, 6)) {
			return mac, nil
		}
	}
	return nil, errors.New("没有可用的网卡地址")
}

func magic(mac net.HardwareAddr) []byte {
	return append(bytes.Repeat([]byte{255}, 6), bytes.Repeat(mac, 16)...)
}

func wake(mac net.HardwareAddr) error {
	conn, err := net.DialUDP("udp4", nil, &net.UDPAddr{IP: net.IPv4bcast, Port: 9})
	if err != nil {
		return err
	}
	defer conn.Close()
	conn.SetWriteDeadline(time.Now().Add(time.Second))
	_, err = conn.Write(magic(mac))
	return err
}
