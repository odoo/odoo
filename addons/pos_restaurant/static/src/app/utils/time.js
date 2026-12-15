const { DateTime, Interval } = luxon;

export function formatDuration(start, end = DateTime.now()) {
    const duration = Interval.fromDateTimes(start, end).toDuration(["hours", "minutes"]);
    if (!duration.isValid || duration.as("minutes") < 1) {
        return false;
    }

    const minutes = Math.floor(duration.minutes);
    const format = [duration.hours && "h'h'", minutes && "m''"].filter(Boolean).join("");
    return duration.toFormat(format);
}
