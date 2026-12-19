"""Run from a trusted Wegram Android checkout. Compiles method excerpts in a temporary JDK harness only."""
from pathlib import Path
import argparse, re, subprocess, tempfile

def select(source, signature):
    a = source.index(signature)
    b = source.index('\n    }', a)
    return source[a:b+6]

def main():
    p = argparse.ArgumentParser()
    p.add_argument('root', nargs='?', default=Path(__file__).resolve().parents[2], type=Path, help='Path to the Wegram Android checkout')
    p.add_argument('--baseline', action='store_true', help='Expect the old cancellation failure')
    args = p.parse_args()
    ui = args.root / 'TMessagesProj/src/main/java/org/telegram/ui'
    news = (ui / 'NewsActivity.java').read_text(encoding='utf-8')
    refresh = (ui / 'Components/FeedRefreshLayout.java').read_text(encoding='utf-8')
    folded = re.search(r'prompt\.folded = \(\) -> \{(.*?)\n            \};',news,re.S).group(1)
    if 'applySourcesToAdded();' not in folded:
        raise ValueError('Review changed folded callback before running')
    snippets = [select(news,'private void '+s) for s in ('answerArchive(boolean include)', 'freezeAddedSources()', 'applySourcesToAdded()', 'saveSources()', 'answerFolders()')]
    snippets.append('void folded() {'+folded+'\n    }')
    snippets += [select(refresh,s) for s in ('public void setRefreshing(boolean refreshing)', 'private void resetIndicator()')]
    snippets += [select(refresh, 'protected void '+n+'()') for n in ['onAttachedToWindow','onDetachedFromWindow']]
    snippets += [select(news, 'public void '+n+'()') for n in ['onPause','onResume']]
    template = Path(__file__).with_name('WegramNewsArchiveProbe.java.in').read_text(encoding='utf-8')
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / 'ArchiveProbe.java'
        src.write_text(template.replace('/*METHODS*/', '\n'.join(snippets)),encoding='utf-8')
        subprocess.run(['java', '-Dfile.encoding=UTF-8', str(src), 'baseline' if args.baseline else 'fixed'], cwd=tmp,check=True)
if __name__=='__main__':
    main()
