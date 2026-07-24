const test = require("node:test")
const assert = require("node:assert/strict")
const path = require("path")
const { buildConfig, demoDir, outputDir, demoFile, pdFileName, phFileName, ptFileName } = require("../../env")

test("demoDir and outputDir are resolved relative to the project root, not a hardcoded drive path", () => {
    assert.ok(path.isAbsolute(demoDir))
    assert.ok(path.isAbsolute(outputDir))
    assert.equal(path.basename(demoDir), "demos")
    assert.equal(demoDir, path.join(__dirname, "..", "..", "demos"))
})

test("buildConfig resolves demo and output paths from the given demo name", () => {
    const config = buildConfig("sample-demo")
    assert.equal(config.demoFile, path.join(demoDir, "sample-demo.dem"))
    assert.equal(config.pdFileName, path.join(outputDir, "sample-demo-pd.csv"))
    assert.equal(config.phFileName, path.join(outputDir, "sample-demo-ph.csv"))
    assert.equal(config.ptFileName, path.join(outputDir, "sample-demo-pt.csv"))
})

test("buildConfig falls back to the default demo when no override or argv is given", () => {
    const originalArgv = process.argv
    process.argv = originalArgv.slice(0, 2)
    try {
        const config = buildConfig()
        assert.match(config.demoFile, /g080-anc\.dem$/)
    } finally {
        process.argv = originalArgv
    }
})

test("the module's default export matches buildConfig()'s default demo", () => {
    const defaultConfig = buildConfig(require("../../env").demoFileInfo)
    assert.equal(demoFile, defaultConfig.demoFile)
    assert.equal(pdFileName, defaultConfig.pdFileName)
    assert.equal(phFileName, defaultConfig.phFileName)
    assert.equal(ptFileName, defaultConfig.ptFileName)
})
