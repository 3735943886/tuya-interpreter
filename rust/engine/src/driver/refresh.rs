//! Periodic refresh (Tuya `UPDATEDPS`): asks a device again for DPs it reports only on a large change, such as a
//! plug's power, current and voltage on a steady load. Turned on per product or device by an override `refresh`
//! block; the device setting `refresh_interval` changes or stops it.
use crate::adapter::Adapter;
use crate::data::*;
use crate::{Output, SendChannel};
use serde::{Deserialize, Serialize};
use serde_json::{Value as V, json};

/// The driver timer that sends the next request.
pub(crate) const TIMER: &str = "refresh";
/// Interval of a `refresh` block that gives none, in seconds.
pub(crate) const DEFAULT_INTERVAL: f64 = 30.0;
/// The shortest interval. It must exceed the host's keepalive (rustuya: a heartbeat after 10 s without a frame
/// sent): each request postpones the keepalive, so a shorter one would starve it, and a device that ignores the
/// request would then send nothing back and be dropped as idle.
pub const MIN_INTERVAL: f64 = 15.0;
pub const MAX_INTERVAL: f64 = 86400.0;
/// Unanswered requests in a row before the next ones back off.
const MISS_LIMIT: u32 = 3;
/// The longest backed-off delay, unless the interval itself is longer.
const BACKOFF_CAP: f64 = 3600.0;
/// A device that reported the codes this close to the next request is asked anyway rather than re-arming a short
/// timer.
const SLACK: f64 = 1.0;

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Refresh {
    /// The block's codes the device has, in block order.
    pub codes: Vec<String>,
    /// Their DP ids as sent: numbers where the id is numeric.
    pub dps: Vec<V>,
    /// Seconds between requests; 0 is off.
    pub interval: f64,
    /// The interval without the device's own block: the setting is saved only when it differs.
    pub base: f64,
    /// Requests sent since the device last reported one of the codes.
    #[serde(default)]
    pub misses: u32,
    /// When the device last reported one of the codes.
    #[serde(default)]
    pub heard: Option<f64>,
}

impl Refresh {
    /// The refresh of a validated, merged override block; `None` without a block or when the device has none of
    /// its codes. `base` is the `refresh` block before the device level.
    pub(crate) fn from_block(block: &V, base: &V, adapter: &Adapter) -> Option<Self> {
        let r = &block["refresh"];
        if !r.is_object() {
            return None;
        }
        let mut codes = vec![];
        let mut dps = vec![];
        for code in items(&r["codes"]) {
            let code = s(code);
            if codes.iter().any(|c| c == code) {
                continue;
            }
            if let Some((id, _)) = adapter.entries.iter().find(|(_, e)| e.code == code) {
                codes.push(code.to_string());
                dps.push(id.parse::<u64>().map_or_else(|_| json!(id), V::from));
            }
        }
        if dps.is_empty() {
            return None;
        }
        Some(Self {
            codes,
            dps,
            interval: r.get("interval").map_or(DEFAULT_INTERVAL, n),
            base: base.get("interval").map_or(DEFAULT_INTERVAL, n),
            misses: 0,
            heard: None,
        })
    }
    /// The same configuration; runtime counters are not compared.
    pub(crate) fn same(&self, other: &Self) -> bool {
        self.codes == other.codes && self.dps == other.dps && self.interval == other.interval
    }
    pub(crate) fn on(&self) -> bool {
        self.interval > 0.0
    }
    /// Note a report: one carrying any of the codes answers the last request.
    pub(crate) fn heard(&mut self, now: f64, codes: &V) {
        if self.codes.iter().any(|c| codes.get(c).is_some()) {
            self.heard = Some(now);
            self.misses = 0;
        }
    }
    pub(crate) fn reset(&mut self) {
        self.misses = 0;
        self.heard = None;
    }
    /// The timer fired: the request to send, if any, and the seconds to the next firing. A device that reported
    /// the codes within the interval is not asked; the timer moves to an interval after that report.
    pub(crate) fn fire(&mut self, now: f64) -> (Option<Output>, f64) {
        if self.misses == 0
            && let Some(heard) = self.heard
        {
            let remaining = heard + self.interval - now;
            if remaining > SLACK {
                return (None, remaining);
            }
        }
        self.misses = self.misses.saturating_add(1);
        let request = Output::SendMessage {
            channel: SendChannel::Refresh,
            json: json!({"dps": self.dps}),
        };
        (Some(request), self.delay())
    }
    /// Seconds after a request to the next one: the interval, doubling after `MISS_LIMIT` unanswered ones.
    fn delay(&self) -> f64 {
        if self.misses < MISS_LIMIT {
            return self.interval;
        }
        let doublings = (self.misses - MISS_LIMIT + 1).min(16);
        (self.interval * f64::from(1u32 << doublings)).min(BACKOFF_CAP.max(self.interval))
    }
    /// The setting's value for the descriptor: whole seconds as an integer.
    pub(crate) fn value(&self) -> V {
        number(self.interval)
    }
}

pub(crate) fn number(v: f64) -> V {
    if v.fract() == 0.0 && v.abs() < 1e15 {
        json!(v as i64)
    } else {
        json!(v)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn refresh(interval: f64) -> Refresh {
        Refresh {
            codes: vec!["cur_power".into()],
            dps: vec![json!(19)],
            interval,
            base: interval,
            misses: 0,
            heard: None,
        }
    }

    #[test]
    fn backs_off_after_unanswered_requests_and_recovers_on_a_report() {
        let mut r = refresh(30.0);
        let delays: Vec<f64> = (0..6).map(|i| r.fire(f64::from(i) * 1000.0).1).collect();
        assert_eq!(delays, [30.0, 30.0, 60.0, 120.0, 240.0, 480.0]);
        r.heard(6000.0, &json!({"cur_power": 5}));
        assert_eq!(r.fire(6030.0).1, 30.0);
    }

    #[test]
    fn backoff_is_capped_but_never_below_the_interval() {
        let mut r = refresh(30.0);
        r.misses = 40;
        assert_eq!(r.fire(0.0).1, 3600.0);
        let mut long = refresh(7200.0);
        long.misses = 40;
        assert_eq!(long.fire(0.0).1, 7200.0);
    }

    #[test]
    fn a_recent_report_postpones_the_request() {
        let mut r = refresh(30.0);
        r.heard(20.0, &json!({"cur_power": 1}));
        assert_eq!(r.fire(30.0), (None, 20.0));
        // Within the slack the request goes out rather than a sub-second timer.
        let (sent, after) = r.fire(49.5);
        assert!(sent.is_some());
        assert_eq!(after, 30.0);
        // A report without the codes is not an answer.
        r.heard(50.0, &json!({"switch_1": true}));
        assert_eq!(r.misses, 1);
    }
}
