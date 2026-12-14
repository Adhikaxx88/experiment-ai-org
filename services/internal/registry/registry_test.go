package registry

import "testing"

func TestCodexCatalogOnly(t *testing.T){
	cat,e:=NewCatalog(`{"small":"fake-codex"}`)
	if e!=nil||!cat.Matches("small","fake-codex")||cat.Matches("small","different")||cat.Matches("missing","fake-codex"){
		t.Fatal("incorrect model catalog binding")
	}
	for _,raw:=range []string{`{}`,`{"small":null}`,`{"small":"fake-codex","small":"different"}`}{
		if _,e:=NewCatalog(raw);e==nil{t.Fatal("invalid registry accepted")}
	}
}
