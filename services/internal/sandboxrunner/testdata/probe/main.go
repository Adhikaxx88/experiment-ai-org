// Test-only guest exercises WASI capabilities without external endpoints.
package main

import (
	"fmt"
	"io"
	"net"
	"os"
	"strings"
	"time"
)

var allocated []byte

func main() {
	switch os.Args[2] {
	case "io":
		p, err := io.ReadAll(os.Stdin)
		if err != nil {
			os.Exit(1)
		}
		parts := strings.SplitN(string(p), "\n", 2)
		if len(parts) != 2 {
			os.Exit(1)
		}
		if _, err = os.ReadFile(parts[0]); err == nil {
			os.Exit(2)
		}
		if err = os.WriteFile(parts[0], []byte("unexpected"), 0600); err == nil {
			os.Exit(3)
		}
		if l, err := net.DialTimeout("tcp", parts[1], 200*time.Millisecond); err == nil {
			l.Close()
			os.Exit(4)
		}
		fmt.Print("denied")
	case "memory":
		allocated = make([]byte, 96<<20)
		fmt.Print(len(allocated))
	case "cpu":
		for {
		}
	}
}
