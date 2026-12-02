// Rasterise the build-up film's stage labels with CoreText (macOS only; used by film_cut.py --buildup).
//   swift scripts/film_buildup_labels.swift <out_dir> <px_size> <font1,font2,...> "label 1" "label 2" ...
// Writes <out_dir>/label_<i>.png (i = 1..n): 8-bit gray+alpha, white glyphs, alpha = antialiased
// coverage, tight width, fixed height (ascent+descent) so every label sits on the same baseline.
// The first installed font of the comma list is used; prints JSON {"font":..., "baseline":..., ...}.
import CoreGraphics
import CoreText
import Foundation
import ImageIO
import UniformTypeIdentifiers

let a = CommandLine.arguments
guard a.count >= 5 else {
    FileHandle.standardError.write("usage: out_dir px_size fonts label...\n".data(using: .utf8)!)
    exit(2)
}
let outDir = a[1]
let size = CGFloat(Double(a[2]) ?? 26)
var font: CTFont? = nil
var used = ""
for name in a[3].split(separator: ",").map(String.init) {
    if name.hasPrefix("/") {               // a font file
        guard FileManager.default.fileExists(atPath: name),
              let ds = CTFontManagerCreateFontDescriptorsFromURL(URL(fileURLWithPath: name) as CFURL) as? [CTFontDescriptor],
              let d = ds.first else { continue }
        font = CTFontCreateWithFontDescriptor(d, size, nil)
        // variable font (SF Mono): weight 500 = medium, like the page's IBM Plex Mono 400/500
        let wght = 0x77676874   // 'wght'
        let vd = CTFontDescriptorCreateWithAttributes([kCTFontVariationAttribute: [wght: 500]] as CFDictionary)
        font = CTFontCreateCopyWithAttributes(font!, size, nil, vd)
        used = (CTFontCopyPostScriptName(font!) as String) + " wght500"
        break
    }
    let f = CTFontCreateWithName(name as CFString, size, nil)
    let ps = CTFontCopyPostScriptName(f) as String
    // CTFontCreateWithName falls back silently: accept only if the family matches what we asked
    let fam = CTFontCopyFamilyName(f) as String
    if ps.lowercased().contains(name.lowercased().replacingOccurrences(of: " ", with: "")) ||
        fam.lowercased() == name.lowercased() {
        font = f; used = ps; break
    }
}
if font == nil { font = CTFontCreateWithName("Menlo-Regular" as CFString, size, nil); used = "Menlo-Regular(fallback)" }
let ascent = CTFontGetAscent(font!), descent = CTFontGetDescent(font!)
let pad: CGFloat = 2
let height = Int(ceil(ascent + descent + 2 * pad))
try? FileManager.default.createDirectory(atPath: outDir, withIntermediateDirectories: true)
var widths: [Int] = []
for (i, text) in a[4...].enumerated() {
    let attrs: [NSAttributedString.Key: Any] = [
        NSAttributedString.Key(kCTFontAttributeName as String): font!,
        NSAttributedString.Key(kCTForegroundColorFromContextAttributeName as String): true,
    ]
    let line = CTLineCreateWithAttributedString(NSAttributedString(string: text, attributes: attrs))
    let w = Int(ceil(CTLineGetTypographicBounds(line, nil, nil, nil) + 2 * pad))
    widths.append(w)
    let cs = CGColorSpace(name: CGColorSpace.linearGray)!   // linear coverage in alpha
    guard let ctx = CGContext(data: nil, width: w, height: height, bitsPerComponent: 8, bytesPerRow: 0,
                              space: cs, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { exit(3) }
    ctx.setShouldAntialias(true)
    ctx.setAllowsFontSmoothing(false)
    ctx.setShouldSmoothFonts(false)
    ctx.setFillColor(gray: 1, alpha: 1)
    ctx.textPosition = CGPoint(x: pad, y: pad + descent)
    CTLineDraw(line, ctx)
    let img = ctx.makeImage()!
    let url = URL(fileURLWithPath: outDir).appendingPathComponent("label_\(i + 1).png")
    let dst = CGImageDestinationCreateWithURL(url as CFURL, UTType.png.identifier as CFString, 1, nil)!
    CGImageDestinationAddImage(dst, img, nil)
    CGImageDestinationFinalize(dst)
}
print("{\"font\": \"\(used)\", \"height\": \(height), \"baseline_from_top\": \(Int(round(pad + ascent))), \"widths\": \(widths)}")
