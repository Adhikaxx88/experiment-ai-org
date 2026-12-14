package contracts

import (
	"encoding/json"
	"os"
	"reflect"
	"testing"
)

func readFixture(t *testing.T, name string, value any) {
	t.Helper()
	data, err := os.ReadFile("../../../tests/t02/" + name + ".json")
	if err != nil {
		t.Fatal(err)
	}
	if err = json.Unmarshal(data, value); err != nil {
		t.Fatal(err)
	}
}

func roundTrip[T Record](t *testing.T, m map[string]map[string]any) {
	name := reflect.TypeFor[T]().Name()
	in := m[name]
	raw, _ := json.Marshal(in)
	value, err := Decode[T](raw)
	if err != nil {
		t.Fatal(name, err)
	}
	body, _ := json.Marshal(value)
	var got map[string]any
	if json.Unmarshal(body, &got) != nil || !reflect.DeepEqual(in, got) {
		t.Fatal(name, "different output")
	}
	for k, v := range in {
		delete(in, k)
		b, _ := json.Marshal(in)
		if Validate(name, b) == nil {
			t.Fatal(name, "missing", k)
		}
		in[k] = v
	}
	for k, v := range map[string]string{"schema_version": "2.0", "oracle": "private", "answer_key": "private"} {
		orig, ok := in[k]
		in[k] = v
		b, _ := json.Marshal(in)
		if Validate(name, b) == nil {
			t.Fatal(name, k)
		}
		if ok {
			in[k] = orig
		} else {
			delete(in, k)
		}
	}
	duplicate := append([]byte(`{"schema_version":"1.0",`), raw[1:]...)
	if Validate(name, duplicate) == nil {
		t.Fatal("duplicate key")
	}
}

func TestV1(t *testing.T) {
	var records map[string]map[string]any
	readFixture(t, "records", &records)
	roundTrip[Case](t, records)
	roundTrip[Run](t, records)
	roundTrip[Task](t, records)
	roundTrip[ActionRequest](t, records)
	roundTrip[Decision](t, records)
	var invalid [][2]json.RawMessage
	readFixture(t, "invalid", &invalid)
	for _, pair := range invalid {
		var name string
		if err := json.Unmarshal(pair[0], &name); err != nil {
			t.Fatal(err)
		}
		b, _ := json.Marshal(records[name])
		var changed map[string]any
		if err := json.Unmarshal(b, &changed); err != nil {
			t.Fatal(err)
		}
		if err := json.Unmarshal(pair[1], &changed); err != nil {
			t.Fatal(err)
		}
		raw, _ := json.Marshal(changed)
		if Validate(name, raw) == nil {
			t.Fatal("invalid input accepted", name, string(pair[1]))
		}
	}
}
