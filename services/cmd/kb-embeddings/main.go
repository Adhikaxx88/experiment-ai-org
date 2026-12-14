package main

import (
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/knowledge"
	"log"
	"net"
	"net/http"
	"os"
	"syscall"
	"time"
)

func main() {
	syscall.Umask(0077)
	// A kernel lock prevents one instance from unlinking another instance's socket.
	lock, err := os.OpenFile("/kb-socket/server.lock", os.O_CREATE|os.O_RDWR, 0600)
	if err != nil {
		log.Fatal(err)
	}
	defer lock.Close()
	if syscall.Flock(int(lock.Fd()), syscall.LOCK_EX|syscall.LOCK_NB) != nil {
		log.Fatal("embedding socket already owned")
	}
	if info, e := os.Lstat(knowledge.SocketPath); e == nil {
		if info.Mode()&os.ModeSocket == 0 {
			log.Fatal("unsafe socket path")
		}
		if e = os.Remove(knowledge.SocketPath); e != nil {
			log.Fatal(e)
		}
	}
	ln, err := net.Listen("unix", knowledge.SocketPath)
	if err != nil {
		log.Fatal(err)
	}
	server := http.Server{Handler: knowledge.EmbeddingHandler(), ReadTimeout: 5 * time.Second, WriteTimeout: 12 * time.Second, MaxHeaderBytes: 4096}
	log.Fatal(server.Serve(ln))
}
