// node --test: the file names whatever their case, and where a write goes.
import { strict as assert } from "node:assert";
import { test } from "node:test";
import { findSpelling, spellings, writeTo } from "./spelling.ts";

const NEW = "reMarkable/rmObsidian settings.json";
const OLD = "reMarkable/rMObsidian settings.json";

await test("a file is found whatever its case, its own spelling first", () => {
	assert.equal(findSpelling(["Notes/a.md", OLD], NEW), OLD);
	assert.equal(findSpelling([OLD, NEW], NEW), NEW);
	assert.equal(findSpelling([NEW], NEW), NEW);
	assert.equal(findSpelling(["Notes/a.md", `${NEW}.bak`, "reMarkable/rmObsidian status.json"], NEW), null);
	assert.deepEqual(spellings(NEW), [NEW, OLD]);
});

await test("a write goes to the spelling that is there", () => {
	const none = () => false;
	// only the old spelling listed: it is written as it is; the server renames, never the plugin
	assert.deepEqual(writeTo(NEW, [OLD], none), { kind: "modify", path: OLD });
	// only the new one
	assert.deepEqual(writeTo(NEW, [NEW], none), { kind: "modify", path: NEW });
	// both, on a disk that keeps case: the new one
	assert.deepEqual(writeTo(NEW, [OLD, NEW], none), { kind: "modify", path: NEW });
});

await test("a file Obsidian does not list yet is written where the disk has it", () => {
	// a disk that keeps case, with only the old spelling
	assert.deepEqual(writeTo(NEW, [], (p) => p === OLD), { kind: "write", path: OLD });
	// a disk that keeps case, with only the new one
	assert.deepEqual(writeTo(NEW, [], (p) => p === NEW), { kind: "write", path: NEW });
	// a disk that ignores case: either spelling answers, the new one is asked first
	assert.deepEqual(writeTo(NEW, [], (p) => p.toLowerCase() === NEW.toLowerCase()), { kind: "write", path: NEW });
});

await test("a new file only when no spelling of it is anywhere", () => {
	assert.deepEqual(writeTo(NEW, ["Notes/a.md"], () => false), { kind: "create", path: NEW });
});

await test("the first run's defaults never go over a file that is there", () => {
	assert.deepEqual(writeTo(NEW, [OLD], () => false, true), { kind: "leave", path: OLD });
	assert.deepEqual(writeTo(NEW, [], (p) => p === OLD, true), { kind: "leave", path: OLD });
	assert.deepEqual(writeTo(NEW, [], () => false, true), { kind: "create", path: NEW });
});
