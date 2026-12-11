import { App, Modal, Setting } from "obsidian";

export interface Line {
	title: string;
	detail: string;
	/** A button for this line, if there is something to do with it. */
	action?: { label: string; run: () => Promise<void> | void };
}

/** A window with a list of things and, for some, one button each. */
export class ListModal extends Modal {
	constructor(
		app: App,
		private heading: string,
		private explain: string,
		private lines: () => Line[],
		private foot?: { label: string; warning?: boolean; run: () => Promise<void> | void },
	) {
		super(app);
	}

	onOpen() {
		this.modalEl.addClass("rmobsidian-list-modal");
		this.titleEl.setText(this.heading);
		this.draw();
	}

	onClose() {
		this.contentEl.empty();
	}

	private draw() {
		const el = this.contentEl;
		el.empty();
		el.createEl("p", { cls: "rmobsidian-modal-explain", text: this.explain });
		const lines = this.lines();
		const list = el.createDiv({ cls: "rmobsidian-list" });
		if (lines.length === 0) list.createDiv({ cls: "rmobsidian-tree-empty", text: "Nothing here." });
		for (const line of lines) {
			const row = new Setting(list).setName(line.title).setDesc(line.detail);
			const action = line.action;
			if (action) {
				row.addButton((button) =>
					button.setButtonText(action.label).onClick(() => {
						button.setDisabled(true);
						void Promise.resolve(action.run()).then(() => this.draw());
					}),
				);
			}
		}
		const foot = new Setting(el.createDiv({ cls: "rmobsidian-modal-foot" }));
		const extra = this.foot;
		if (extra && lines.length > 0) {
			foot.addButton((button) => {
				button.setButtonText(extra.label).onClick(() => {
					void Promise.resolve(extra.run()).then(() => this.close());
				});
				if (extra.warning) button.setClass("mod-warning");
			});
		}
		foot.addButton((button) => button.setButtonText("Close").onClick(() => this.close()));
	}
}

/** A warning that has to be agreed to before something lasting is switched on. */
export class AgreeModal extends Modal {
	private agreed = false;

	constructor(
		app: App,
		private heading: string,
		private warning: string[],
		private promise: string,
		private confirm: string,
		private done: (agreed: boolean) => void,
	) {
		super(app);
	}

	onOpen() {
		this.titleEl.setText(this.heading);
		const el = this.contentEl;
		for (const text of this.warning) el.createEl("p", { text });
		const label = el.createEl("label", { cls: "rmobsidian-agree" });
		const box = label.createEl("input", { type: "checkbox" });
		label.createSpan({ text: this.promise });
		let go: { setDisabled: (off: boolean) => unknown } | null = null;
		box.addEventListener("change", () => go?.setDisabled(!box.checked));
		new Setting(el.createDiv({ cls: "rmobsidian-modal-foot" }))
			.addButton((button) => button.setButtonText("Cancel").onClick(() => this.close()))
			.addButton((button) => {
				go = button;
				button
					.setButtonText(this.confirm)
					.setClass("mod-warning")
					.setDisabled(true)
					.onClick(() => {
						this.agreed = true;
						this.close();
					});
			});
	}

	onClose() {
		this.contentEl.empty();
		this.done(this.agreed);
	}
}
