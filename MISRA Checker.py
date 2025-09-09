import sys
import re
from pathlib import Path
from typing import Dict, List
import pandas as pd

def app_base_dir() -> Path:
    # Executable folder (PyInstaller) or script folder (normal Python)
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent
    return Path(__file__).parent

def load_rule_counts(html_path: Path) -> Dict[str, int]:

    all_tables = pd.read_html(html_path, header=0)
    rule_tables = []
    for df in all_tables:
        cols = [c.strip().lower() for c in df.columns.astype(str)]
        if {'rule', 'category', 'violations', 'deviations'}.issubset(set(cols)):
            rule_tables.append(df)
    if not rule_tables:
        raise RuntimeError(f"No suitable rule summary table in {html_path.name}")

    rules_df = pd.concat(rule_tables, ignore_index=True)
    rules_df.columns = [str(c).strip() for c in rules_df.columns]
    rules_df = rules_df[['Rule', 'Category', 'Violations', 'Deviations']].copy()

    for col in ['Violations', 'Deviations']:
        rules_df[col] = pd.to_numeric(rules_df[col], errors='coerce').fillna(0).astype(int)

    rules_df['Total'] = rules_df['Violations'] + rules_df['Deviations']
    return {str(row['Rule']).strip(): int(row['Total']) for _, row in rules_df.iterrows()}

def parse_rule_list(cell_text: str) -> List[str]:

    cell_text = (cell_text or '').strip()
    if not cell_text:
        return []
    parts = [p.strip() for p in cell_text.split(',') if p.strip()]
    return [f"M3CM Rule-{p}" for p in parts]

def parse_template_rows(md_text: str):

    row_re = re.compile(
        r"^\s*\|\s*(\d+)\s*\|\s*([^|]*)\|\s*([^|]*)\|\s*([^|]*)\|\s*([^|]*)\|",
        re.MULTILINE
    )
    for m in row_re.finditer(md_text):
        row_no = int(m.group(1))
        category = m.group(2).strip()
        mand = m.group(3).strip()
        req  = m.group(4).strip()
        adv  = m.group(5).strip()
        yield row_no, category, mand, req, adv

def summarize_from_template(md_text: str, rule_counts: Dict[str, int]) -> pd.DataFrame:

    rows = []
    for row_no, category, mand, req, adv in parse_template_rows(md_text):
        cnt_m = sum(rule_counts.get(r, 0) for r in parse_rule_list(mand))
        cnt_r = sum(rule_counts.get(r, 0) for r in parse_rule_list(req))
        cnt_a = sum(rule_counts.get(r, 0) for r in parse_rule_list(adv))
        verdict = 'NG' if (cnt_m > 0 or cnt_r > 0 or cnt_a > 0) else 'OK'
        rows.append({
            'Row': row_no,
            'Category': category,
            'Mandatory': cnt_m,
            'Required': cnt_r,
            'Advisory': cnt_a,
            'Verdict': verdict
        })

    # Return empty frame with expected columns if nothing parsed
    if not rows:
        return pd.DataFrame(columns=['Row', 'Category', 'CNT_M', 'CNT_R', 'CNT_A', 'VERDICT'])
    return pd.DataFrame(rows).sort_values('Row')

def find_template_md(base_dir: Path) -> Path:

    candidate = base_dir / 'SPEC.md'
    if candidate.exists():
        return candidate
    for p in base_dir.glob('*.md'):
        try:
            text = p.read_text(encoding='utf-8', errors='ignore')
        except Exception:
            continue
        if '%CNT_M_' in text and '%VERDICT_' in text:
            return p
    raise FileNotFoundError('Markdown template not found next to the executable')

def main():
    base = app_base_dir()
    md_path = find_template_md(base)
    md_text = md_path.read_text(encoding='utf-8')

    # 1) Search Markdown template in the same directory of the exe (done above)
    # 2) Search each HTML with '_MCR_' in filenames in the same directory
    html_files = [p for p in base.glob('*.html') if '_MCR_' in p.name]
    if not html_files:
        print('No HTML files with pattern "_MCR_" found next to the executable.')
        return

    # 3) Save one CSV per input HTML, same basename, .csv extension
    for html in html_files:
        try:
            rule_counts = load_rule_counts(html)
            summary_df = summarize_from_template(md_text, rule_counts)
            out_csv = html.with_suffix('.csv')
            summary_df.to_csv(out_csv, index=False)
            print(f"Wrote: {out_csv.name}")
        except Exception as e:
            print(f"Failed to process {html.name}: {e}")

if __name__ == '__main__':
    main()
