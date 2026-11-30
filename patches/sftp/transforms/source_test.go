package main

import (
	"go/ast"
	"go/types"
	"strings"
	"testing"
)

func TestHooksIgnoreLayoutAndFollowForwardedFunction(t *testing.T) {
	s := parseSource([]byte(`package model
 type Sync struct { NewUpstreamField int; Provider int; GenerateConflictDoc bool }
 func NewSync() *Sync {return &Sync{GenerateConflictDoc:false, NewUpstreamField:99, Provider:ProviderSiYuan}}
 func GetCloudRepoSnapshots(page int) int { return snapshotsByTime(page,0,0) }
 func snapshotsByTime(page,start,end int) int {switch provider {case conf.ProviderLocal: return page; default: return 0}}
 `))
	s.field("Sync", "SFTP *SFTP")
	s.defaults("Sync", map[string]string{"Provider": "ProviderS3", "GenerateConflictDoc": "true"})
	s.extendCase("GetCloudRepoSnapshots", "conf.ProviderLocal")
	result := string(s.finish())
	for _, want := range []string{"NewUpstreamField: 99", "GenerateConflictDoc: true", "Provider: ProviderS3", "case conf.ProviderLocal, conf.ProviderSFTP:", "return snapshotsByTime(page, 0, 0)"} {
		if !strings.Contains(result, want) {
			t.Fatalf("missing %s in %s", want, result)
		}
	}
}

func TestAmbiguousProviderHookFailsClosed(t *testing.T) {
	defer func() {
		if recover() == nil {
			t.Fatal("ambiguous hook must require compatibility review")
		}
	}()
	s := parseSource([]byte(`package model
 func f(){switch first {case conf.ProviderLocal:}; switch second {case conf.ProviderLocal:}}`))
	s.extendCase("f", "conf.ProviderLocal")
}

func TestSyncAdmissionFollowsPolicyWhenExtracted(t *testing.T) {
	const policy = `switch provider {
	case conf.ProviderSiYuan: return IsSubscriber()
	case conf.ProviderWebDAV, conf.ProviderLocal, conf.ProviderS3: if !IsPaidUser() { return false }
	}; return true`
	for name, source := range map[string]string{
		"inline":   "func checkSync() bool {" + policy + "}",
		"delegate": "func checkSync() bool { ok := allowSync(); notify(ok); return ok }; func allowSync() bool {" + policy + "}",
	} {
		t.Run(name, func(t *testing.T) {
			const other = `func configure() { switch provider {case conf.ProviderWebDAV, conf.ProviderLocal, conf.ProviderS3: audit(IsPaidUser())} }`
			src := parseSource([]byte("package model\n" + other + "\n" + source))
			src.extendSyncAdmission()
			result := parseSource(src.finish())
			if strings.Contains(result.text(result.fn("configure")), "ProviderSFTP") ||
				!strings.Contains(string(result.src), "conf.ProviderS3, conf.ProviderSFTP:\n\t\tif !IsPaidUser()") {
				t.Fatalf("SFTP must share the existing admission check: %s", result.src)
			}
		})
	}
}

func TestSyncAdmissionRejectsMissingOrAmbiguousPolicy(t *testing.T) {
	const decision = `switch provider {case conf.ProviderLocal, conf.ProviderS3, conf.ProviderWebDAV: if !IsPaidUser() { return }};`
	for name, body := range map[string]string{"missing": "", "ambiguous": decision + decision} {
		t.Run(name, func(t *testing.T) {
			defer func() {
				if recover() == nil {
					t.Fatal("uncertain admission policy must stop preparation")
				}
			}()
			parseSource([]byte("package model\nfunc check() {" + body + "}")).extendSyncAdmission()
		})
	}
}

func TestStableUpdatePreservesReleaseSelection(t *testing.T) {
	const fixture = `package model
	var conf = struct{ UpdateChannelStable string }{"stable"}
	var selected string
	func getGitHubUpdateRelease(channel string, force bool) (*int, error) { return nil, nil }
	func remember(release *int) {}
	func getUpdateRelease(force bool) (*int, error) { channel := selected; `
	for name, body := range map[string]string{
		"early return": `if channel == conf.UpdateChannelStable { return getStableUpdateRelease(force) }
			return getGitHubUpdateRelease(channel, force)`,
		"cache result": `var release *int; var err error
			if channel == conf.UpdateChannelStable { release, err = getStableUpdateRelease(force) } else { release, err = getGitHubUpdateRelease(channel, force) }
			if err == nil { remember(release) }; return release, err`,
	} {
		t.Run(name, func(t *testing.T) {
			src := parseSource([]byte(fixture + body + "}"))
			src.redirectStableUpdate()
			got := parseSource(src.finish())
			if _, err := (&types.Config{}).Check("model", got.fs, []*ast.File{got.file}, nil); err != nil {
				t.Fatal(err)
			}
			expected := strings.Replace(body, "getStableUpdateRelease(force)", "getGitHubUpdateRelease(conf.UpdateChannelStable, force)", 1)
			if string(got.src) != string(parseSource([]byte(fixture+expected+"}")).finish()) {
				t.Fatal("release selection or result handling changed outside the stable lookup")
			}
		})
	}
}
