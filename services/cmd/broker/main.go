package main

import (
	"context"
	"database/sql"
	"log"
	"os"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/health"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
	_ "github.com/lib/pq"
)

func main(){
	gateway,runner:=os.Getenv("GATEWAY_URL"),os.Getenv("RUNNER_URL")
	ready:=func(ctx context.Context)bool{return health.Probe(ctx,gateway)&&health.Probe(ctx,runner)}
	switch os.Getenv("NUSA_QUOTA_ENABLED"){
	case "","0":
		health.Run(ready);return
	case "1":
	default:log.Fatal("invalid quota configuration")
	}
	token,err:=quota.ReadToken(os.Getenv("NUSA_GATEWAY_TOKEN_FILE"))
	if err!=nil{log.Fatal("invalid quota service credential")}
	db,err:=sql.Open("postgres","sslmode=disable connect_timeout=2")
	if err!=nil{log.Fatal("cannot configure quota database")}
	defer db.Close()
	db.SetMaxOpenConns(4);db.SetMaxIdleConns(2)
	h,err:=quota.NewHandler(quota.Ledger{DB:db},token)
	if err!=nil{log.Fatal("invalid quota handler")}
	health.RunWith(func(ctx context.Context)bool{
		var ok bool
		return db.QueryRowContext(ctx,"SELECT to_regclass('gateway_t09.call_quota_reservations') IS NOT NULL").Scan(&ok)==nil&&ok&&ready(ctx)
	},h)
}
