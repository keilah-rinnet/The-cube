# Pre-live checklist

Do not set `Config.paper_trading` to `False` until every item below is complete.

## Code and tests

- [ ] Install dependencies from `requirements-dev.txt`.
- [ ] Run `pytest` and confirm all tests pass.
- [ ] Review `logs/audit.jsonl` and `logs/alerts.jsonl`.
- [ ] Confirm no unresolved `UNKNOWN` order exists in `logs/live_state.json`.
- [ ] Verify the strategy on real historical data.
- [ ] Verify out-of-sample and walk-forward results.

## Broker and account

- [ ] Use an OANDA practice account or MT5 demo account first.
- [ ] Verify the exact instrument symbol.
- [ ] Verify contract size, volume step, minimum volume, and stop distances.
- [ ] Verify the bot tag or MT5 magic number is unique.
- [ ] Confirm no unintended open or pending bot orders exist.
- [ ] Confirm the kill-switch procedure works.

## Forward testing

- [ ] Run paper-only mode for several weeks.
- [ ] Compare paper signals with broker candles and fills.
- [ ] Confirm spread and slippage behavior.
- [ ] Restart the process and verify state restoration.
- [ ] Simulate network failures and broker rejections.
- [ ] Verify daily loss and trade limits survive restart.

## Controlled live launch

- [ ] Change `paper_trading` to `False` deliberately.
- [ ] Use the smallest permitted position size.
- [ ] Monitor the first trades manually.
- [ ] Stop immediately if logs, fills, or risk values differ from expectations.
