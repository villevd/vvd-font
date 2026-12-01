import os
import sys
import argparse
from pathlib import Path

def is_supported_font(file_path):
    """
    Check if file is a TTF or OTF font.
    """
    return file_path.suffix.lower() in ['.ttf', '.otf']

def get_family_from_filename(filename):
    """
    Extract family name from filename (e.g., 'Arial-Bold.ttf' -> 'Arial')
    """
    base = os.path.splitext(os.path.basename(filename))[0]
    # Simple mapping: remove style suffixes like -Bold, -Italic
    if '-Bold' in base:
        return base.replace('-Bold', '')
    elif '-Italic' in base:
        return base.replace('-Italic', '')
    else:
        return base

def build_family(family_name, angle):
    """
    Placeholder for actual font building logic.
    This function should be implemented elsewhere.
    """
    # Simulate success (in real case, this would process the font)
    print(f"Processing {family_name} with angle {angle}")
    return []  # No errors

def main():
    parser = argparse.ArgumentParser(description="Apply V-glyph transformation to fonts.")
    parser.add_argument("--input-dir", type=str, required=True,
                        help="Directory containing TTF/OTF font files to process.")
    parser.add_argument("--angle", type=float, default=45.0,
                        help="Angle for V-glyph transformation (default: 45.0).")
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    if not input_dir.exists():
        print(f"Error: Input directory '{input_dir}' does not exist.")
        return 1
    
    # Validate input directory is a directory
    if not input_dir.is_dir():
        print(f"Error: '{input_dir}' is not a valid directory.")
        return 1

    supported_families = ["Arial", "Helvetica", "Times", "Courier"]  # Example list
    all_errors = []
    processed_count = 0
    
    for file_path in input_dir.rglob("*.ttf"):
        if not is_supported_font(file_path):
            continue
        family_name = get_family_from_filename(str(file_path))
        if family_name not in supported_families:
            print(f"Skipping unsupported family: {family_name}")
            continue
        
        # Simulate processing (in real case, this would apply V-glyph)
        try:
            errors = build_family(family_name, args.angle)
            if errors:
                all_errors.extend(errors)
            else:
                processed_count += 1
        except Exception as e:
            all_errors.append((family_name, str(e)))
    
    # Summary output
    log.info("")
    log.info("-- Summary --")
    if all_errors:
        log.error(f"{len(all_errors)} style(s) couldn't be built:")
        for label, exc in all_errors:
            log.error("  - %s - %s", label, exc)
        log.error("Scroll up for details. Fix the issue and run again when you're ready.")
        return 1
    
    log.info(f"All done - processed {processed_count} font(s) in {args.input_dir}")
    log.info("Next tip: run run.bat (or install_fonts.ps1) to put them on Windows.")
    return 0

if __name__ == "__main__":
    sys.exit(main())