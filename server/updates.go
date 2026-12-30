package main

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"crypto/ed25519"
	"errors"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"
)

const packageLimit = 256 << 20

var versionPattern = regexp.MustCompile("^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")

func trusted(dir string, data, signature []byte) bool {
	key, err := os.ReadFile(filepath.Join(dir, "release.pub"))
	return err == nil && len(key) == ed25519.PublicKeySize && ed25519.Verify(key, data, signature)
}

func verifyBundle(dir string, blob []byte) (string, error) {
	invalid := errors.New("升级包签名或版本无效，请检查发布公钥")
	if len(blob) <= 64 || len(blob) > packageLimit || !trusted(dir, blob[64:], blob[:64]) {
		return "", invalid
	}
	gz, err := gzip.NewReader(bytes.NewReader(blob[64:]))
	if err != nil {
		return "", invalid
	}
	defer gz.Close()
	archive := tar.NewReader(gz)
	header, err := archive.Next()
	if err != nil || header.Name != "ThinOS-linux/VERSION" || header.Size > 65 {
		return "", invalid
	}
	raw, err := io.ReadAll(archive)
	version := strings.TrimSpace(string(raw))
	if err != nil || !versionPattern.MatchString(version) {
		return "", invalid
	}
	return version, nil
}

func (s *service) upload(w http.ResponseWriter, r *http.Request, actor string) {
	data, err := io.ReadAll(http.MaxBytesReader(w, r.Body, packageLimit))
	if err != nil {
		failure(w, 413, "上传失败，最大 256 MiB")
		return
	}
	version, err := verifyBundle(s.dir, data)
	if err != nil {
		failure(w, 400, err.Error())
		return
	}
	tx, err := s.db.Begin()
	if err != nil {
		failure(w, 500, "无法写入升级包")
		return
	}
	defer tx.Rollback()
	_, err = tx.Exec("INSERT INTO releases VALUES(?,?,?,?)", digest(data), version, time.Now().Unix(), data)
	if err != nil || audit(tx, "upload", version, actor) != nil || tx.Commit() != nil {
		failure(w, 409, "版本重复或写入失败")
		return
	}
	respond(w, 200, map[string]string{"version": version})
}

func (a *agent) stage(binding binding, job task) error {
	response, err := a.request(binding, "/api/fleet/download?id="+job.Release, nil)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	data, err := io.ReadAll(io.LimitReader(response.Body, packageLimit+1))
	if err != nil || digest(data) != job.Release {
		return errors.New("升级包校验失败")
	}
	version, err := verifyBundle(a.dir, data)
	if err != nil {
		return err
	}
	if version == a.version {
		return errors.New("已安装此版本")
	}
	tmp, err := os.CreateTemp(a.dir, ".upgrade-*")
	if err != nil {
		return err
	}
	defer os.Remove(tmp.Name())
	_, err = tmp.Write(data)
	if err = errors.Join(err, tmp.Sync(), tmp.Close()); err != nil {
		return err
	}
	a.mu.Lock()
	defer a.mu.Unlock()
	current, err := a.binding()
	if err != nil || current.Token != binding.Token {
		return denied
	}
	if time.Now().Unix() >= job.Expires {
		return errors.New("任务已过期")
	}
	if err = os.Link(tmp.Name(), filepath.Join(a.dir, "upgrade.ready")); err != nil {
		return errors.New("已有待安装升级包或无法暂存")
	}
	return nil
}
