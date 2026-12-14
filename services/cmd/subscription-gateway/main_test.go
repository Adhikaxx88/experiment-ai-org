//go:build linux

package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestConfigurationRequiresExplicitEnable(t *testing.T) {
	t.Setenv("NUSA_CODEX_ENABLED","0")
	t.Setenv("NUSA_GATEWAY_TOKEN_FILE","/unavailable")
	s,e:=configured()
	if e!=nil{t.Fatal(e)}
	s.Close();if e=s.Release();e!=nil{t.Fatal(e)}
	t.Setenv("NUSA_CODEX_ENABLED","1")
	if _,e=configured();e==nil{t.Fatal("missing token accepted")}
}
func TestOperatorConfiguration(t *testing.T){
	root:=t.TempDir()
	home:=filepath.Join(root,"home");state:=filepath.Join(root,"jobs")
	for _,p:=range []string{home,state}{if e:=os.Mkdir(p,0700);e!=nil{t.Fatal(e)}}
	tokenPath:=filepath.Join(root,"token");binary:=filepath.Join(root,"codex")
	if e:=os.WriteFile(tokenPath,[]byte(strings.Repeat("t",32)+"\n"),0600);e!=nil{t.Fatal(e)}
	if e:=os.WriteFile(binary,[]byte("#!/bin/sh\nexit 99\n"),0700);e!=nil{t.Fatal(e)}
	for k,v:=range map[string]string{"NUSA_CODEX_ENABLED":"1","NUSA_GATEWAY_TOKEN_FILE":tokenPath,"NUSA_CODEX_BINARY":binary,"NUSA_CODEX_HOME":home,"NUSA_GATEWAY_STATE_DIR":state,"NUSA_CODEX_MODELS":`{"test":"fake"}`}{t.Setenv(k,v)}
	t.Setenv("NUSA_QUOTA_URL","")
	if _,e:=configured();e==nil{t.Fatal("enabled gateway accepted missing quota endpoint")}
	t.Setenv("NUSA_QUOTA_URL","http://127.0.0.1:1587")
	s,e:=configured()
	if e!=nil{t.Fatal(e)}
	s.Close();if e=s.Release();e!=nil{t.Fatal(e)}
	t.Setenv("NUSA_CODEX_HOME",state)
	if _,e=configured();e==nil{t.Fatal("shared auth and journal accepted")}
}
