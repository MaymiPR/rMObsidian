import { App, Modal, Setting, setIcon } from "obsidian";
import { Piece, Row, sideBySide, wordPieces } from "./model";

export type Choice = "remarkable" | "obsidian" | "both";

/** The two versions of a note side by side, and three ways to settle them. */
export class CompareModal extends Modal {
	constructor(
		app: App,
		private path: string,
		private remarkable: string,
		private obsidian: string,
		private settle: (choice: Choice) => Promise<void>,
	) {
		super(app);
	}

	onOpen() {
		this.modalEl.addClass("rmobsidian-compare-modal");
		const cut = this.path.lastIndexOf("/");
		this.titleEl.setText(this.path.slice(cut + 1).replace(/\.md$/, ""));
		const el = this.contentEl;
		el.createDiv({
			cls: "rmobsidian-modal-explain",
			text: `${cut < 0 ? "" : this.path.slice(0, cut) + " · "}Changed on the reMarkable and here before the two could sync. The note holds the reMarkable's version for now.`,
		});

		const rows = sideBySide(this.remarkable, this.obsidian);
		const differing = rows.filter((row) => row.kind !== "same").length;
		const view = el.createDiv({ cls: "rmobsidian-compare" });
		const head = view.createDiv({ cls: "rmobsidian-compare-head" });
		this.columnHead(head, "remarkable", "remarkable", "On the reMarkable");
		this.columnHead(head, "obsidian", "vault", "In this vault");
		const body = view.createDiv({ cls: "rmobsidian-compare-body" });
		for (const row of rows) this.drawRow(body, row);

		const foot = el.createDiv({ cls: "rmobsidian-modal-foot" });
		foot.createDiv({
			cls: "rmobsidian-count",
			text: differing === 1 ? "1 line differs" : `${differing} lines differ`,
		});
		const pick = (choice: Choice) => () => {
			void this.settle(choice).then(() => this.close());
		};
		new Setting(foot)
			.addButton((button) => button.setButtonText("Keep the reMarkable's").setTooltip("The note stays as it is now").onClick(pick("remarkable")))
			.addButton((button) => button.setButtonText("Keep this vault's").setTooltip("Your version replaces the reMarkable's").onClick(pick("obsidian")))
			.addButton((button) =>
				button.setButtonText("Keep both").setTooltip("Every line of either version, once, in order").setCta().onClick(pick("both")),
			);
	}

	onClose() {
		this.contentEl.empty();
	}

	private columnHead(el: HTMLElement, side: "remarkable" | "obsidian", icon: string, label: string) {
		const cell = el.createDiv({ cls: `rmobsidian-compare-title rmobsidian-side-${side}` });
		setIcon(cell.createSpan({ cls: "rmobsidian-compare-icon" }), icon);
		cell.createSpan({ text: label });
	}

	private drawRow(el: HTMLElement, row: Row) {
		const line = el.createDiv({ cls: `rmobsidian-compare-row is-${row.kind}` });
		this.drawCell(line, "remarkable", row.remarkable, row.kind === "changed" ? row.obsidian : null);
		this.drawCell(line, "obsidian", row.obsidian, row.kind === "changed" ? row.remarkable : null);
	}

	private drawCell(el: HTMLElement, side: "remarkable" | "obsidian", text: string | null, other: string | null) {
		const cell = el.createDiv({ cls: `rmobsidian-compare-cell rmobsidian-side-${side}` });
		if (text === null) {
			cell.addClass("is-missing");
			return;
		}
		if (text === "") {
			cell.setText(" ");
			return;
		}
		const pieces: Piece[] = other === null ? [{ text, differs: false }] : wordPieces(text, other);
		for (const piece of pieces) {
			if (piece.differs) cell.createSpan({ cls: "rmobsidian-word", text: piece.text });
			else cell.appendText(piece.text);
		}
	}
}
