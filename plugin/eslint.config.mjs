import { defineConfig, globalIgnores } from "eslint/config";
import obsidianmd from "eslint-plugin-obsidianmd";

export default defineConfig([
	globalIgnores(["node_modules", "main.js", "esbuild.config.mjs", ".cmtest"]),
	...obsidianmd.configs.recommended,
	{
		// The name is the project's name, which holds the name of the app it connects to. The rule guards the
		// community directory, where this plugin is not listed: it is installed from this repository's releases.
		files: ["manifest.json"],
		rules: { "obsidianmd/validate-manifest": "off" },
	},
	{
		// The declarative settings API needs app 1.13. The settings screen is drawn by hand so that it is the
		// same on every version from minAppVersion.
		files: ["src/main.ts"],
		rules: { "obsidianmd/settings-tab/prefer-setting-definitions": "off" },
	},
	{
		languageOptions: {
			parserOptions: {
				projectService: { allowDefaultProject: ["eslint.config.*"] },
			},
		},
	},
]);
