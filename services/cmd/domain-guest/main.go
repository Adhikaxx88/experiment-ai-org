// The WASI guest receives a tool name and bounded input from the broker runner.
package main

import (
	"fmt"
	"io"
	"os"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/sandbox"
)

func main() {
	if len(os.Args) != 3 {
		os.Exit(2)
	}
	input, err := io.ReadAll(io.LimitReader(os.Stdin, 65537))
	if err != nil {
		os.Exit(2)
	}
	output, err := sandbox.RunTool(os.Args[1], os.Args[2], string(input))
	if err != nil {
		os.Exit(1)
	}
	if _, err = fmt.Fprint(os.Stdout, string(output)); err != nil {
		os.Exit(1)
	}
}
