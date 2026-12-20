# Mimir cloud service dashboard

Open [Mimir Cloud Operations](https://us-east-1.console.aws.amazon.com/cloudwatch/home?region=us-east-1#dashboards/dashboard/Mimir-Cloud-Operations). The alarm list separates production service health, monitoring coverage, the cloud observer heartbeat and isolated stage availability. A monitoring coverage alarm can fire while public requests still succeed.

During the first online staging control on December 19, 2026, the 18:05 UTC AWS/ApplicationELB sample had a one-minute maximum of zero healthy hosts. The three independent production observations for that same five-minute window each had a minimum of one. The staging fallback restarted the approved web container at 18:17:44 UTC. Private sign-in and dashboard subsequently passed. The first production sample followed deployment of the independent observer, so the earlier gap represents absent observations.

The four CloudWatch chart images were checked against GetMetricStatistics for the exact deployed dimensions, units, period, statistic and UTC window from 17:45 to 18:35. Production journey, coverage and heartbeat were initially superimposed at one. They now occupy separate charts, so an operator can distinguish them at the normal viewing size. This verifies chart readback for the online control. Controlled loss of observation and the authenticated final console review remain outstanding.
