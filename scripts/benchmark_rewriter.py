"""Synthetic local inference probe; machine-readable evidence, no public quality claim."""
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from writinglab.rewriter import rewrite
from writinglab.text import tokens

SAMPLES = [
    'The review included 24 studies published between 2019 and 2023. The results suggest that the intervention may improve attendance, but they do not establish a causal relationship. Smith and Jones (2023) recommend further trials before wider adoption.',
    'In March 2024, Riverstone Labs tested 18 samples at 20 degrees Celsius. The team did not identify a statistically significant difference between the two methods [4]. These preliminary results may not apply to samples stored at lower temperatures.',
    'The pilot served 120 households for six months. Approximately 35% reported shorter waiting times. This finding describes an association and does not demonstrate that the programme caused the improvement. The authors recommend an independent follow-up study [12].',
    'Dr Maya Rao wrote, "The evidence is preliminary." Her report did not recommend replacing the existing procedure. It instead proposed a small, supervised trial that could help identify unexpected effects before any decision about expansion was made.',
    'The software processed 240 records in 12 seconds on the test machine. This measurement excludes file upload and network delays. It should not be interpreted as a guaranteed response time for other devices or larger workloads.',
    'Participants could leave the study at any time without losing access to services. No payment depended on the answers they provided. The consent form explained that the project might collect incomplete results if people withdrew before the final interview.',
    'A battery capacity of 50 watt-hours does not imply five hours of operation. Runtime also depends on the load, conversion efficiency, and operating conditions. The estimate assumes a constant load of 10 watts and excludes additional losses.',
    'The company reported revenue of 2.4 million euros in 2023, compared with 2.1 million euros in 2022. These figures do not establish profitability because operating costs and other expenses are not included in the comparison.',
    'The historian distinguished the date of the letter from the date it entered the archive. The document was written in 1884, but the catalogue records its acquisition in 1921. Treating those dates as interchangeable would change the argument.',
    'Students who attended the optional workshops had higher average scores. However, attendance was not randomly assigned, and prior motivation may explain part of the difference. The analysis therefore cannot establish a causal effect of the workshops.'
]

def main():
    results = []
    for i, text in enumerate(SAMPLES):
        result = rewrite(text)
        results.append(result | {'sample': i+1, 'words': len(tokens(text)), 'human_quality_review': 'pending'})
        print('Completed sample', i+1, 'seconds', result['seconds'], 'reported changes', len(result['preservation']['changes']), flush=True)
    # One longer stress probe measures throughput, not production p95 or preservation reliability.
    long_text = ' '.join(SAMPLES)
    result = rewrite(long_text)
    results.append(result | {'sample': 'long_probe', 'words': len(tokens(long_text)), 'human_quality_review': 'pending'})
    folder = ROOT/'runtime'/'verification'
    folder.mkdir(exist_ok=True)
    (folder/'rewriter-probes.json').write_text(json.dumps({'scope':'synthetic local probes only; no SLA or aggregate semantic-equivalence claim','results':results},indent=2),encoding='utf-8')
    print('Long probe:', len(tokens(long_text)), 'words;', result['seconds'], 'seconds',flush=True)

if __name__ == '__main__':
    main()
