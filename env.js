const path = require("path")

const DEFAULT_DEMO = "g080-anc"

const demoDir = path.join(__dirname, "demos")
const outputDir = path.join(__dirname, "tests", "outputs")

function buildConfig(demoFileInfo = process.argv[2] || DEFAULT_DEMO){
    const outputName = path.join(outputDir, demoFileInfo)

    return {
        demoFileInfo,
        demoFile: path.join(demoDir, `${demoFileInfo}.dem`),
        pdFileName: `${outputName}-pd.csv`,
        phFileName: `${outputName}-ph.csv`,
        ptFileName: `${outputName}-pt.csv`,
    }
}

module.exports = { ...buildConfig(), buildConfig, demoDir, outputDir }
