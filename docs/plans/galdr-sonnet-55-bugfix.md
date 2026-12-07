# Galdr Sonnet 5.5 request compatibility

On 2026-12-07, production PIP 90 passed structural validation but three Galdr attempts received HTTP 400 and returned the PIP to Submitted. The live environment had `GALDR_MODEL=claude-sonnet-5-5`.

Using synthetic prompts and the production provider configuration, the actual SDK returned HTTP 400 mentioning temperature for both `1.0` (Galdr) and `0.2` (summary). Omitting temperature succeeded. The production error logs suppressed the provider body, so this controlled comparison supplies the missing discriminating evidence.

The previous adapter transport test used a generic model ID and asserted that temperature was sent. It did not test the configured Sonnet 5.5 model's sampling restrictions, so it could pass despite the incompatible request. The new regression covers both callers' values over the real SDK's local HTTP transport and verifies omission; the generic-model test retains its existing sampling assertion. The candidate adapter was also executed in memory against the real provider with synthetic prompts for both settings; both returned text successfully. This did not deploy the candidate or alter PIP 90.
