from pathlib import Path
import tomllib

ROOT = Path(__file__).resolve().parents[1]

def load(root=ROOT):
    cfg = {name: tomllib.loads((root/'config'/f'{name}.toml').read_text(encoding='utf-8-sig'))
           for name in ('omega','modes','projects','resources','providers','policies','isolation')}
    limits = cfg['omega']
    if (limits['max_workers'] != 1 or limits['delegation_depth'] != 0 or
            cfg['policies']['automatic_spend'] != 0 or
            not 0 < limits['attempt_seconds'] <= 600 or
            not 0 < limits['task_seconds'] <= 1800 or
            not 0 <= limits['transient_retries'] <= 2 or
            not 1 <= limits['max_candidates'] <= 3):
        raise ValueError('unsupported limits')
    return cfg
