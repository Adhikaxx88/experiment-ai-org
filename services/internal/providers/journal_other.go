//go:build !linux

package providers

import ("errors"; "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota")

type journal struct{}

func NewPersistentServer(string, map[string]string, Adapter, string) (*Server, error) {
	return nil, errors.New("linux gateway runtime required")
}
func (*journal) reserve(*entry) error { return errors.New("linux gateway runtime required") }
func (s *Server) Release() error { return nil }

func (*journal) saveReceipt(*entry, *quota.Receipt) error { return errors.New("linux gateway runtime required") }
