#!/usr/bin/env python3
"""Deterministic *model* of the article's GitLab CI decision logic.
This is NOT GitLab's rules evaluator or a GitLab server integration test.
"""
import argparse, json, re
from dataclasses import dataclass, asdict

BRANCH_PATTERN = r'^(dev|development|develop|main|master)$'

def listed(branch, enabled=True):
    return bool(enabled and branch and re.fullmatch(BRANCH_PATTERN, branch))

@dataclass
class Scenario:
    key: str
    source: str
    target: str | None
    open_mr: bool
    allowed_filter: bool = True
    kind: str = 'push'

CASES = [
    Scenario('listed-to-unlisted', 'development', 'scratch/experiment', True),
    Scenario('feature-to-listed', 'feature/x', 'development', True),
    Scenario('listed-to-listed', 'development', 'main', True),
    Scenario('unlisted-to-unlisted', 'feature/x', 'scratch/experiment', True),
    Scenario('listed-no-mr', 'development', None, False),
    Scenario('unfiltered-open-mr', 'feature/x', 'scratch/experiment', True, False),
    Scenario('triggered-list-branch', 'development', None, True, True, 'trigger'),
]

def evaluate(s: Scenario, after: bool):
    source_ok = listed(s.source, s.allowed_filter)
    target_ok = listed(s.target, s.allowed_filter)
    # Model: a branch push creates a branch pipeline unless workflow suppresses it.
    # Triggers are NOT subject to the push-only suppression in the public lab YAML.
    suppress = s.kind == 'push' and s.open_mr and (
        (not after) or (not s.allowed_filter) or (not source_ok)
    )
    branch_pipeline = not suppress
    # For MR contexts, the job allowlist checks target only (before), both (after).
    # Empty allowlist means no allowlist filtering; gate stays on.
    mr_pipeline = s.target is not None and s.open_mr and s.kind == 'push'
    mr_gate = mr_pipeline and (
        (not s.allowed_filter) or target_ok or (after and source_ok)
    )
    branch_gate = branch_pipeline and (not s.allowed_filter or source_ok)
    # Gate result is existence only, never an assertion that a scanner ran or passed.
    subject = None
    if mr_gate:
        if after and s.allowed_filter and source_ok and not target_ok:
            subject = s.source
        else:
            subject = s.target
    return {
        'branch_pipeline': branch_pipeline,
        'branch_gate': branch_gate,
        'mr_pipeline': mr_pipeline,
        'mr_gate': mr_gate,
        'gate_count': int(branch_gate) + int(mr_gate),
        'mr_subject': subject,
    }

def run_checks():
    pre = {s.key: evaluate(s, False) for s in CASES}
    post = {s.key: evaluate(s, True) for s in CASES}
    assert pre['listed-to-unlisted']['gate_count'] == 0
    assert post['listed-to-unlisted']['gate_count'] == 2
    assert post['listed-to-unlisted']['mr_subject'] == 'development'
    assert pre['feature-to-listed']['gate_count'] == post['feature-to-listed']['gate_count'] == 1
    assert pre['listed-to-listed']['gate_count'] == 1
    assert post['listed-to-listed']['gate_count'] == 2
    assert pre['unlisted-to-unlisted']['gate_count'] == post['unlisted-to-unlisted']['gate_count'] == 0
    assert pre['listed-no-mr']['gate_count'] == post['listed-no-mr']['gate_count'] == 1
    assert post['unfiltered-open-mr']['gate_count'] == 1
    assert post['triggered-list-branch']['branch_pipeline'] is True
    for s in CASES:
        if s.allowed_filter and (listed(s.source) or listed(s.target)) and s.kind == 'push':
            assert post[s.key]['gate_count'] >= 1, s.key
    return pre, post

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', action='store_true', help='Output JSON to stdout')
    args = ap.parse_args()
    before, after = run_checks()
    if args.json:
        print(json.dumps({'test_type':'synthetic model, not a live GitLab run',
            'cases': [{**asdict(s), 'before':before[s.key], 'after':after[s.key]} for s in CASES]}, indent=2))
    else:
        print('LOCAL MODEL VERIFICATION — NOT LIVE GITLAB')
        print(f"{'SCENARIO':26} {'BEFORE':18} {'AFTER':18} {'AFTER MR SUBJECT'}")
        print('─'*87)
        for s in CASES:
            a=before[s.key]; b=after[s.key]
            fmt=lambda x: f"{x['gate_count']} gate(s), {'B+MR' if x['branch_pipeline'] and x['mr_pipeline'] else 'BRANCH' if x['branch_pipeline'] else 'MR' if x['mr_pipeline'] else 'NONE'}"
            print(f"{s.key:26} {fmt(a):18} {fmt(b):18} {b['mr_subject'] or '—'}")
        print('\n7 model scenarios passed; no live GitLab instance was contacted.')
