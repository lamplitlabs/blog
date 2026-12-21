// Command sizeprobe uses only the v1 encoding/json API, so building it with
// and without GOEXPERIMENT=nojsonv2 shows what the v2 engine adds to a
// binary that never imports encoding/json/v2.
package main

import (
	"encoding/json"
	"fmt"
	"os"
)

type req struct {
	Path  string   `json:"path"`
	Flags []string `json:"flags,omitempty"`
}

func main() {
	var r req
	if err := json.NewDecoder(os.Stdin).Decode(&r); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	b, _ := json.Marshal(r)
	fmt.Println(string(b))
}
