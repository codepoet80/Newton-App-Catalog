// Reads words, one a line, and prints those macOS's spelling checker knows
// (American English), one a line. Used by documents.py to put back the
// spaces of lines that ran together.
import AppKit
let checker = NSSpellChecker.shared
checker.setLanguage("en_US")
while let w = readLine() {
    let r = checker.checkSpelling(of: w, startingAt: 0)
    if r.location == NSNotFound { print(w) }
}
