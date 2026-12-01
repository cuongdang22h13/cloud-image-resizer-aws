"""Export genuine CloudWatch widget images and filtered processing logs for the report.

The PNGs are rendered by the AWS GetMetricWidgetImage API, not simulated charts.
Run the smoke test before exporting to create both completed and failed jobs.
"""
import argparse
import base64
import json
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--aws-exe', default=shutil.which('aws') or str(Path.home() / 'AppData/Local/CodexAwsTools/cli/Amazon/AWSCLIV2/aws.exe'))
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    deployment = json.loads((here / 'deployment.json').read_text(encoding='utf-8-sig'))
    profile, region, stack = (deployment[key] for key in ('Profile', 'Region', 'StackName'))
    output = here.parents[1] / 'assets' / 'evidence'
    output.mkdir(parents=True, exist_ok=True)

    def aws(*parts):
        result = subprocess.run(
            [args.aws_exe, *parts, '--profile', profile, '--region', region, '--output', 'json', '--no-cli-pager'],
            capture_output=True, text=True, encoding='utf-8', check=True,
        )
        return json.loads(result.stdout)

    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=8)
    common = dict(region=region, width=1200, height=440, view='timeSeries', period=300,
                  timezone='+0700', start=start.isoformat(), end=end.isoformat(), legend={'position': 'bottom'})
    widgets = [
        dict(common, title='Completed and failed processing executions', stat='Sum',
             metrics=[[stack, 'SuccessfulImages'], [stack, 'FailedImages']]),
        dict(common, title='Successful worker duration in milliseconds',
             metrics=[[stack, 'ProcessingMilliseconds', {'stat': 'Average', 'label': 'Average'}],
                      [stack, 'ProcessingMilliseconds', {'stat': 'Maximum', 'label': 'Maximum'}]]),
        dict(common, title='Resize Lambda invocations and unhandled runtime errors', stat='Sum',
             metrics=[['AWS/Lambda', 'Invocations', 'FunctionName', deployment['ResizeFunction']],
                      ['AWS/Lambda', 'Errors', 'FunctionName', deployment['ResizeFunction']]]),
    ]
    for index, widget in enumerate(widgets, 1):
        response = aws('cloudwatch', 'get-metric-widget-image', '--metric-widget', json.dumps(widget), '--output-format', 'png')
        (output / f'cloudwatch-widget-{index}.png').write_bytes(base64.b64decode(response['MetricWidgetImage']))

    events = aws('logs', 'filter-log-events', '--log-group-name', f'/aws/lambda/{stack}-resize',
                 '--start-time', str(int(start.timestamp() * 1000)), '--end-time', str(int(end.timestamp() * 1000)),
                 '--filter-pattern', '{ $.event = "resize_finished" }')
    logs = []
    for event in events.get('events', []):
        try:
            entry = json.loads(event['message'])
        except ValueError:
            continue
        if entry.get('event') == 'resize_finished':
            logs.append({
                'timestamp_utc': datetime.fromtimestamp(event['timestamp'] / 1000, timezone.utc).isoformat(),
                'job_id': entry['job_id'], 'status': entry['status'], 'duration_ms': entry['duration_ms'],
            })
    logs.sort(key=lambda entry: entry['timestamp_utc'], reverse=True)
    # Prefer the job ids in the latest integration test, so report evidence is traceable.
    smoke = json.loads((here / 'smoke-results.json').read_text(encoding='utf-8'))
    ids = {entry['job_id'] for entry in smoke['results']}
    selected = [entry for entry in logs if entry['job_id'] in ids]
    assert selected and any(entry['status'] == 'failed' for entry in selected), 'Run smoke_test.py first, then export monitoring again'
    metric_data = {}
    for name, statistics in [('SuccessfulImages', ['Sum']), ('FailedImages', ['Sum']), ('ProcessingMilliseconds', ['Average', 'Maximum'])]:
        response = aws('cloudwatch', 'get-metric-statistics', '--namespace', stack, '--metric-name', name,
                       '--start-time', start.isoformat(), '--end-time', end.isoformat(), '--period', '300',
                       '--statistics', *statistics)
        metric_data[name] = response['Datapoints']
    report = {
        'exported_at_utc': end.isoformat(), 'region': region, 'dashboard': deployment['DashboardName'],
        'source': 'AWS CloudWatch GetMetricWidgetImage, GetMetricStatistics and FilterLogEvents APIs',
        'window_start_utc': start.isoformat(), 'window_end_utc': end.isoformat(),
        'widgets': widgets, 'latest_smoke_job_logs': selected, 'metrics': metric_data,
        'notes': 'Execution counts can include duplicate event deliveries. ProcessingMilliseconds includes completed jobs only. Lambda Errors differs from handled invalid-image failures.',
    }
    (output / 'cloudwatch-evidence.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Exported three AWS-rendered widgets and {len(selected)} processing log records')


if __name__ == '__main__':
    main()
