package main

import "testing"

func TestAlertLifecycle(t *testing.T) {
	s := fleetFixture(t)
	id := fleetDevice(t, s, "lab")
	tx, err := s.db.Begin()
	if err != nil {
		t.Fatal(err)
	}
	defer tx.Rollback()
	for i, v := range []string{"86", "85", "84"} {
		if err = sampleMetrics(tx, id, int64(10+i), map[string]string{"温度": v}); err != nil {
			t.Fatal(err)
		}
	}
	var total, ended int
	if err = tx.QueryRow("SELECT count(*),max(ended) FROM alerts").Scan(&total, &ended); err != nil || total != 1 || ended != 12 {
		t.Fatal(total, ended, err)
	}
}
