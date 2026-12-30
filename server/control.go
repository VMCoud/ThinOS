package main

import (
	"errors"
	"net/netip"
	"strings"
)

func validateControl(c command) error {
	invalid := errors.New("设备控制参数无效")
	a := c.Params
	for k, v := range a {
		if len(v) > 256 || strings.ContainsAny(v, "\x00\r\n") {
			return invalid
		}
		switch k {
		case "target", "action", "address", "gateway", "dns", "size", "rate", "rotate", "relative", "other", "type":
		default:
			return invalid
		}
	}
	if c.Kind == "inventory" {
		return nil
	}
	if !validText(a["target"], 256) || strings.HasPrefix(a["target"], "-") {
		return invalid
	}
	action := a["action"]
	switch c.Kind {
	case "sound":
		if a["type"] != "sink" && a["type"] != "source" || action != "default" && action != "volume" && action != "mute" && action != "unmute" || c.Value < 0 || c.Value > 100 {
			return invalid
		}
	case "ipv4":
		if action == "manual" {
			ip, e := netip.ParsePrefix(a["address"])
			if e != nil || !ip.Addr().Is4() {
				return invalid
			}
		} else if action != "auto" {
			return invalid
		}
		for _, v := range strings.Fields(strings.ReplaceAll(a["dns"]+","+a["gateway"], ",", " ")) {
			if ip, e := netip.ParseAddr(v); e != nil || !ip.Is4() {
				return invalid
			}
		}
	case "display":
		if a["size"] == "" || a["rate"] == "" {
			return invalid
		}
	case "bluetooth":
		if action != "connect" && action != "disconnect" {
			return invalid
		}
	case "printer":
		if action != "default" && action != "test" {
			return invalid
		}
	case "storage":
		if action != "mount" && action != "unmount" {
			return invalid
		}
	case "wifi", "wifiOff":
	default:
		return invalid
	}
	return nil
}
