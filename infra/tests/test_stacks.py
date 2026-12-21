"""CDK assertion tests for Mimir infra stacks.

All tests use aws_cdk.assertions — no AWS API calls are made.
Fake VPC / hosted-zone objects are injected so lookups are bypassed.
"""
import aws_cdk as cdk
import pytest
from aws_cdk import assertions, aws_ec2 as ec2, aws_route53 as route53

from stacks.app_stack import MimirApp
from stacks.backups_stack import MimirBackups
from stacks.dns_stack import MimirDns
from stacks.network_stack import MimirNetwork

# ── Shared fixtures ───────────────────────────────────────────────────────────

ACCOUNT = "123456789012"
REGION = "us-east-1"
VPC_ID = "vpc-aaaabbbb"
RDS_SG_ID = "sg-rdsrdsrds"
ACM_CERT_ARN = (
    "arn:aws:acm:us-east-1:123456789012:certificate/test-cert-aaaa-bbbb"
)
DOMAIN = "example.com"

CDK_ENV = cdk.Environment(account=ACCOUNT, region=REGION)


def _fake_vpc(stack: cdk.Stack) -> ec2.IVpc:
    return ec2.Vpc.from_lookup(
        stack,
        "FakeVpc",
        vpc_id=VPC_ID,
    )


def _fake_zone(stack: cdk.Stack) -> route53.IHostedZone:
    return route53.HostedZone.from_hosted_zone_attributes(
        stack,
        "FakeZone",
        hosted_zone_id="Z1234567890",
        zone_name=DOMAIN,
    )


# ── MimirNetwork ──────────────────────────────────────────────────────────────


class TestMimirNetwork:
    @pytest.fixture
    def template(self) -> assertions.Template:
        app = cdk.App(context=VPC_CONTEXT)
        stack = MimirNetwork(
            app,
            "TestNetwork",
            vpc_id=VPC_ID,
            huginn_rds_sg_id=RDS_SG_ID,
            env=CDK_ENV,
        )
        return assertions.Template.from_stack(stack)

    def test_mimir_eb_security_group_created(self, template):
        template.has_resource_properties(
            "AWS::EC2::SecurityGroup",
            {"GroupName": "mimir-eb"},
        )

    def test_eb_sg_allows_http_80(self, template):
        template.has_resource_properties(
            "AWS::EC2::SecurityGroup",
            {
                "SecurityGroupIngress": assertions.Match.array_with([
                    assertions.Match.object_like({
                        "IpProtocol": "tcp",
                        "FromPort": 80,
                        "ToPort": 80,
                        "CidrIp": "0.0.0.0/0",
                    })
                ])
            },
        )

    def test_eb_sg_allows_https_443(self, template):
        template.has_resource_properties(
            "AWS::EC2::SecurityGroup",
            {
                "SecurityGroupIngress": assertions.Match.array_with([
                    assertions.Match.object_like({
                        "IpProtocol": "tcp",
                        "FromPort": 443,
                        "ToPort": 443,
                        "CidrIp": "0.0.0.0/0",
                    })
                ])
            },
        )

    def test_rds_ingress_rule_on_5432_created(self, template):
        template.has_resource_properties(
            "AWS::EC2::SecurityGroupIngress",
            {
                "GroupId": RDS_SG_ID,
                "IpProtocol": "tcp",
                "FromPort": 5432,
                "ToPort": 5432,
            },
        )


# ── MimirApp ──────────────────────────────────────────────────────────────────

VPC_CONTEXT = {
    "vpc-provider:account=123456789012:filter.vpc-id=vpc-aaaabbbb:region=us-east-1:returnAsymmetricSubnets=true": {
        "vpcId": VPC_ID,
        "vpcCidrBlock": "172.31.0.0/16",
        "availabilityZones": [],
        "subnetGroups": [
            {
                "name": "Public",
                "type": "Public",
                "subnets": [
                    {"subnetId": "subnet-aaa", "availabilityZone": "us-east-1a",
                     "cidr": "172.31.0.0/20", "routeTableId": "rtb-aaa"},
                    {"subnetId": "subnet-bbb", "availabilityZone": "us-east-1b",
                     "cidr": "172.31.16.0/20", "routeTableId": "rtb-bbb"},
                ],
            }
        ],
        "vpnGatewayId": None,
    },
}


class TestMimirApp:
    @pytest.fixture
    def template(self) -> assertions.Template:
        app = cdk.App(context=VPC_CONTEXT)
        net = MimirNetwork(
            app, "Net",
            vpc_id=VPC_ID,
            huginn_rds_sg_id=RDS_SG_ID,
            env=CDK_ENV,
        )
        stack = MimirApp(
            app, "TestApp",
            vpc=net.vpc,
            eb_sg=net.eb_sg,
            acm_cert_arn=ACM_CERT_ARN,
            env=CDK_ENV,
        )
        return assertions.Template.from_stack(stack)

    def test_eb_application_named_mimir(self, template):
        template.has_resource_properties(
            "AWS::ElasticBeanstalk::Application",
            {"ApplicationName": "mimir"},
        )

    def test_two_eb_environments_created(self, template):
        template.resource_count_is("AWS::ElasticBeanstalk::Environment", 2)

    def test_eb_env_prod_exists(self, template):
        template.has_resource_properties(
            "AWS::ElasticBeanstalk::Environment",
            {"EnvironmentName": "mimir-prod"},
        )

    def test_eb_env_idle_exists(self, template):
        template.has_resource_properties(
            "AWS::ElasticBeanstalk::Environment",
            {"EnvironmentName": "mimir-idle"},
        )

    def test_eb_max_size_is_one(self, template):
        """Cap ASG scale-out — cost downsizing (Phase 1)."""
        template.has_resource_properties(
            "AWS::ElasticBeanstalk::Environment",
            {
                "OptionSettings": assertions.Match.array_with([
                    assertions.Match.object_like({
                        "Namespace": "aws:autoscaling:asg",
                        "OptionName": "MaxSize",
                        "Value": "1",
                    })
                ])
            },
        )

    def test_eb_prod_is_single_instance(self, template):
        """Both envs are SingleInstance after downsizing cutover."""
        template.has_resource_properties(
            "AWS::ElasticBeanstalk::Environment",
            {
                "EnvironmentName": "mimir-prod",
                "OptionSettings": assertions.Match.array_with([
                    assertions.Match.object_like({
                        "Namespace": "aws:elasticbeanstalk:environment",
                        "OptionName": "EnvironmentType",
                        "Value": "SingleInstance",
                    })
                ]),
            },
        )

    def test_eb_idle_is_single_instance(self, template):
        """Idle env is SingleInstance (no ALB)."""
        template.has_resource_properties(
            "AWS::ElasticBeanstalk::Environment",
            {
                "EnvironmentName": "mimir-idle",
                "OptionSettings": assertions.Match.array_with([
                    assertions.Match.object_like({
                        "Namespace": "aws:elasticbeanstalk:environment",
                        "OptionName": "EnvironmentType",
                        "Value": "SingleInstance",
                    })
                ]),
            },
        )

    def test_eb_template_omits_secrets_without_dotenv(self, template):
        """Secrets come from .env at deploy time, not from committed JSON."""
        template.all_resources_properties(
            "AWS::ElasticBeanstalk::Environment",
            {
                "OptionSettings": assertions.Match.not_(
                    assertions.Match.array_with([
                        assertions.Match.object_like({
                            "OptionName": "DATABASE_URL",
                        }),
                    ])
                ),
            },
        )

    def test_health_check_url_configured(self, template):
        template.has_resource_properties(
            "AWS::ElasticBeanstalk::Environment",
            {
                "OptionSettings": assertions.Match.array_with([
                    assertions.Match.object_like({
                        "Namespace": "aws:elasticbeanstalk:application",
                        "OptionName": "Application Healthcheck URL",
                        "Value": "/health/",
                    })
                ])
            },
        )

    def test_galdr_use_target_state_enabled(self, template):
        template.has_resource_properties(
            "AWS::ElasticBeanstalk::Environment",
            {
                "OptionSettings": assertions.Match.array_with([
                    assertions.Match.object_like({
                        "Namespace": "aws:elasticbeanstalk:application:environment",
                        "OptionName": "GALDR_USE_TARGET_STATE",
                        "Value": "true",
                    })
                ])
            },
        )

    def test_cloudwatch_log_group_created(self, template):
        template.has_resource_properties(
            "AWS::Logs::LogGroup",
            {"LogGroupName": "/mimir/web"},
        )

    def test_app_stack_does_not_recreate_retired_production_alarms(self, template):
        retired = {"mimir-http-5xx-rate", "mimir-rds-cpu-high", "mimir-eb-unhealthy"}
        alarms = template.find_resources("AWS::CloudWatch::Alarm").values()
        assert retired.isdisjoint(alarm["Properties"]["AlarmName"] for alarm in alarms)

    def test_5xx_filter_counts_only_structured_completion_events(self, template):
        template.has_resource_properties("AWS::Logs::MetricFilter", {
            "FilterPattern": '{ ($.event = "http_response") && ($.status_code >= 500) && ($.status_code < 600) }',
            "MetricTransformations": [{"MetricNamespace": "Mimir", "MetricName": "Http5xxErrors",
                                       "MetricValue": "1", "DefaultValue": 0}],
        })

    def test_slot_alarms_use_distinct_metrics(self, template):
        for slot, metric in (("mimir-prod", "Http5xxErrorsMimirprod"),
                             ("mimir-idle", "Http5xxErrorsMimiridle")):
            template.has_resource_properties("AWS::CloudWatch::Alarm", {
                "AlarmName": f"{slot}-http-5xx-rate", "MetricName": metric, "Statistic": "Sum",
            })
            template.has_resource_properties("AWS::Logs::MetricFilter", {
                "FilterPattern": assertions.Match.string_like_regexp(f'environment = "{slot}"'),
            })

    def test_eb_unhealthy_alarms_for_prod_and_idle(self, template):
        for suffix in ("prod", "idle"):
            template.has_resource_properties(
                "AWS::CloudWatch::Alarm",
                {"AlarmName": f"mimir-eb-unhealthy-{suffix}"},
            )


# ── MimirBackups ──────────────────────────────────────────────────────────────


class TestMimirBackups:
    @pytest.fixture
    def template(self) -> assertions.Template:
        app = cdk.App()
        stack = MimirBackups(app, "TestBackups", env=CDK_ENV)
        return assertions.Template.from_stack(stack)

    def test_backup_bucket_created(self, template):
        template.has_resource_properties(
            "AWS::S3::Bucket",
            {
                "BucketName": f"mimir-db-backups-{ACCOUNT}",
                "PublicAccessBlockConfiguration": assertions.Match.object_like({
                    "BlockPublicAcls": True,
                    "BlockPublicPolicy": True,
                }),
            },
        )

    def test_backup_bucket_encryption(self, template):
        template.has_resource_properties(
            "AWS::S3::Bucket",
            {
                "BucketEncryption": assertions.Match.object_like({
                    "ServerSideEncryptionConfiguration": assertions.Match.any_value(),
                }),
            },
        )

    def test_db_backup_managed_policy(self, template):
        template.has_resource_properties(
            "AWS::IAM::ManagedPolicy",
            {"ManagedPolicyName": "MimirDbBackup"},
        )

    def test_lifecycle_expire_pre_migrate(self, template):
        template.has_resource_properties(
            "AWS::S3::Bucket",
            {
                "LifecycleConfiguration": assertions.Match.object_like({
                    "Rules": assertions.Match.array_with([
                        assertions.Match.object_like({
                            "Id": "ExpirePreMigrate",
                            "Prefix": "pre-migrate/",
                            "Status": "Enabled",
                        }),
                    ]),
                }),
            },
        )


class TestMimirAppCiSsm:
    @pytest.fixture
    def template(self) -> assertions.Template:
        app = cdk.App(context=VPC_CONTEXT)
        net = MimirNetwork(
            app, "Net",
            vpc_id=VPC_ID,
            huginn_rds_sg_id=RDS_SG_ID,
            env=CDK_ENV,
        )
        stack = MimirApp(
            app, "TestApp",
            vpc=net.vpc,
            eb_sg=net.eb_sg,
            acm_cert_arn=ACM_CERT_ARN,
            env=CDK_ENV,
        )
        return assertions.Template.from_stack(stack)

    def test_ci_policy_includes_ssm_send_command(self, template):
        template.has_resource_properties(
            "AWS::IAM::ManagedPolicy",
            {
                "ManagedPolicyName": "mimir-ci-policy",
                "PolicyDocument": assertions.Match.object_like({
                    "Statement": assertions.Match.array_with([
                        assertions.Match.object_like({
                            "Sid": "SSMPreDeployBackup",
                            "Action": assertions.Match.array_with([
                                "ssm:SendCommand",
                            ]),
                        }),
                        assertions.Match.object_like({
                            "Sid": "S3BackupBucket",
                            "Action": assertions.Match.array_with([
                                "s3:GetObject",
                                "s3:PutObject",
                            ]),
                        }),
                    ]),
                }),
            },
        )


# ── MimirDns ──────────────────────────────────────────────────────────────────

ZONE_CONTEXT = {
    "hosted-zone:account=123456789012:domainName=example.com:region=us-east-1": {
        "Id": "/hostedzone/ZFAKEZONEID",
        "Name": "example.com.",
    }
}


class TestMimirDns:
    @pytest.fixture
    def template(self) -> assertions.Template:
        app = cdk.App(context=ZONE_CONTEXT)
        stack = MimirDns(
            app, "TestDns",
            domain=DOMAIN,
            acm_cert_arn=ACM_CERT_ARN,
            env=CDK_ENV,
        )
        return assertions.Template.from_stack(stack)

    def test_cloudfront_distribution_created(self, template):
        template.resource_count_is("AWS::CloudFront::Distribution", 1)

    def test_distribution_uses_mimir_cert(self, template):
        template.has_resource_properties(
            "AWS::CloudFront::Distribution",
            {
                "DistributionConfig": assertions.Match.object_like({
                    "ViewerCertificate": assertions.Match.object_like({
                        "AcmCertificateArn": ACM_CERT_ARN,
                    })
                })
            },
        )

    def test_distribution_domain_name_is_mimir_subdomain(self, template):
        template.has_resource_properties(
            "AWS::CloudFront::Distribution",
            {
                "DistributionConfig": assertions.Match.object_like({
                    "Aliases": ["mimir.example.com"],
                })
            },
        )

    def test_https_redirect_enabled(self, template):
        template.has_resource_properties(
            "AWS::CloudFront::Distribution",
            {
                "DistributionConfig": assertions.Match.object_like({
                    "DefaultCacheBehavior": assertions.Match.object_like({
                        "ViewerProtocolPolicy": "redirect-to-https",
                    })
                })
            },
        )

    def test_route53_cname_custom_resource_created(self, template):
        template.resource_count_is("AWS::CloudFormation::CustomResource", 1)

    def test_cname_targets_mimir_subdomain(self, template):
        template.has_resource_properties(
            "AWS::CloudFormation::CustomResource",
            {"RecordName": "mimir.example.com."},
        )
