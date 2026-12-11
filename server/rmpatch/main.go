// rmpatch replaces or adds files inside one existing document on a reMarkable cloud
// (rmfakecloud), keeping the document's ID, then updates the cloud's root so reMarkables
// pick up the change. It is built inside the rmapi source tree and uses rmapi's own
// sync code (api/sync15), the same code rmapi uses for "put --content-only".
//
// Usage: rmpatch <documentId> <name>=<localfile> [<name>=<localfile> ...]
//
// <name> is the file's name inside the document, for example
//   <documentId>/<pageId>.rm   a page
//   <documentId>.content       the page list
//   <documentId>.metadata      name, parent, timestamps
// Config and tokens come from RMAPI_CONFIG and RMAPI_HOST, as for rmapi.
package main

import (
	"encoding/hex"
	"errors"
	"fmt"
	"os"
	"strings"

	"github.com/juruen/rmapi/api"
	"github.com/juruen/rmapi/api/sync15"
	"github.com/juruen/rmapi/transport"
)

type change struct {
	name, path, hash string
	size             int64
}

func main() {
	if len(os.Args) < 3 {
		fmt.Fprintln(os.Stderr, "usage: rmpatch <documentId> <name>=<localfile> [...]")
		os.Exit(2)
	}
	docID := os.Args[1]
	var changes []change
	for _, arg := range os.Args[2:] {
		name, path, ok := strings.Cut(arg, "=")
		if !ok || !strings.HasPrefix(name, docID) {
			fail(fmt.Errorf("bad argument %q: want <documentId>…=<localfile>", arg))
		}
		hash, size, err := sync15.FileHashAndSize(path)
		if err != nil {
			fail(err)
		}
		changes = append(changes, change{name, path, hex.EncodeToString(hash), size})
	}

	var err error
	for attempt := 0; attempt < 2; attempt++ {
		// Second attempt renews the user token, as rmapi itself does.
		httpCtx := api.AuthHttpCtx(attempt > 0, true)
		if err = patch(httpCtx, docID, changes); err == nil {
			fmt.Println("ok")
			return
		}
		if !errors.Is(err, transport.ErrUnauthorized) {
			break
		}
	}
	fail(err)
}

func patch(httpCtx *transport.HttpClientCtx, docID string, changes []change) error {
	storage := sync15.NewBlobStorage(httpCtx)
	tree, err := sync15.BuildTree(storage)
	if err != nil {
		return err
	}
	return sync15.Sync(storage, tree, func(t *sync15.HashTree) error {
		doc, err := t.FindDoc(docID)
		if err != nil {
			return err
		}
		for _, c := range changes {
			r, err := os.Open(c.path)
			if err != nil {
				return err
			}
			err = storage.UploadBlob(c.hash, c.name, r)
			r.Close()
			if err != nil {
				return err
			}
			var entry *sync15.Entry
			for _, f := range doc.Files {
				if f.DocumentID == c.name {
					entry = f
					break
				}
			}
			if entry == nil {
				doc.Files = append(doc.Files, &sync15.Entry{
					Hash: c.hash, Type: sync15.FileType, DocumentID: c.name, Size: c.size})
			} else {
				entry.Hash, entry.Size = c.hash, c.size
			}
		}
		total := int64(0)
		for _, f := range doc.Files {
			total += f.Size
		}
		doc.Size = total
		if err := doc.Rehash(); err != nil {
			return err
		}
		if err := t.Rehash(); err != nil {
			return err
		}
		index, err := doc.IndexReader()
		if err != nil {
			return err
		}
		return storage.UploadBlob(doc.Hash, doc.DocumentID+".docSchema", index)
	}, true)
}

func fail(err error) {
	fmt.Fprintln(os.Stderr, "rmpatch:", err)
	os.Exit(1)
}
