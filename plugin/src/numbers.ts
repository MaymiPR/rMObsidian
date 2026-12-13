import { RangeSetBuilder, Text } from "@codemirror/state";
import { Decoration, DecorationSet, EditorView, ViewPlugin, ViewUpdate } from "@codemirror/view";
import { editorInfoField } from "obsidian";
import { ShownNumber, remarkableNumbers } from "./model";

/**
 * An editor extension that shows list numbers the way the reMarkable counts and writes them
 * (1. at the first level, a. at the second, i. at the third), in notes
 * for which `applies` says yes.
 *
 * The typed number is not replaced: it stays in the line, shrunk to nothing, and the
 * reMarkable's number is drawn in its place at the editor's own text size (see styles.css).
 * Replacing it would take it out of the editor's list styling. Because the typed number
 * takes no room, "10." shown as "3." lines up with the single-digit items around it, as
 * it does on the reMarkable. A number the cursor is in shows as typed, so it can be edited.
 */
export function remarkableNumbering(applies: (path: string) => boolean) {
	return ViewPlugin.fromClass(
		class {
			decorations: DecorationSet;
			private numbers: (ShownNumber | null)[] = [];
			private counted: Text | null = null;

			constructor(view: EditorView) {
				this.decorations = this.build(view);
			}

			update(update: ViewUpdate) {
				// Rebuilt on every update: a changed setting arrives as an update that changes
				// neither the text nor the selection.
				this.decorations = this.build(update.view);
			}

			private build(view: EditorView): DecorationSet {
				const builder = new RangeSetBuilder<Decoration>();
				const path = view.state.field(editorInfoField, false)?.file?.path;
				const doc = view.state.doc;
				if (!path || !applies(path) || doc.length > 400_000) return builder.finish();
				if (this.counted !== doc) {
					// Counted over the whole note, not only the lines on screen: a list that
					// starts above the screen has to be counted from its first item.
					this.numbers = remarkableNumbers(doc.toString().split("\n"));
					this.counted = doc;
				}
				const ranges = view.state.selection.ranges;
				// The size the editor draws its text at, for the number drawn in place.
				const size = getComputedStyle(view.contentDOM).fontSize;
				for (const { from, to } of view.visibleRanges) {
					const last = doc.lineAt(to).number;
					for (let n = doc.lineAt(from).number; n <= last; n++) {
						const number = this.numbers[n - 1];
						if (!number || String(number.typed) === number.label) continue;
						const start = doc.line(n).from;
						const from = start + number.from;
						const to = start + number.to;
						// the cursor is in or right beside the number: show what is typed
						if (ranges.some((range) => range.from <= to + 1 && range.to >= from)) continue;
						builder.add(
							from,
							to,
							Decoration.mark({
								class: "rmobsidian-renumber",
								attributes: { "data-remarkable": number.label, style: `--rmobsidian-size: ${size}` },
							}),
						);
					}
				}
				return builder.finish();
			}
		},
		{ decorations: (plugin) => plugin.decorations },
	);
}
