from datetime import UTC,datetime,timedelta
import pytest
from scripts.operations.daily_backup_evidence import summarize

NOW=datetime(2026,12,20,1,tzinfo=UTC)
DB={"DBInstanceIdentifier":"huginn-db","DBInstanceArn":"arn:aws:rds:us-east-1:411113550285:db:huginn-db",
    "DBInstanceStatus":"available","BackupRetentionPeriod":7,"LatestRestorableTime":NOW-timedelta(minutes=4)}
SNAP={"DBInstanceIdentifier":"huginn-db","Status":"available","SnapshotType":"automated","SnapshotCreateTime":NOW-timedelta(hours=6),"DBSnapshotIdentifier":"rds:huginn-db-test"}


def test_summarize_with_native_restore_point_and_empty_jobs_counts_both_sources():
    evidence=summarize(DB,[SNAP],[],NOW)
    assert evidence["restorable_age_seconds"]==240 and evidence["retention_days"]==7
    assert evidence["aws_backup_jobs"]=={} and evidence["latest_automated_snapshot"]==SNAP["DBSnapshotIdentifier"]


def test_summarize_with_failed_backup_records_original_job():
    job={"ResourceArn":DB["DBInstanceArn"],"State":"FAILED","BackupJobId":"original"}
    assert summarize(DB,[SNAP],[job],NOW)["unsuccessful_jobs"]==["original"]


def test_summarize_with_no_available_snapshot_preserves_missing_evidence():
    assert summarize(DB,[],[],NOW)["latest_automated_snapshot"] is None


def test_summarize_with_unrelated_db_refuses():
    with pytest.raises(ValueError):
        summarize({**DB,"DBInstanceIdentifier":"other"},[],[],NOW)
