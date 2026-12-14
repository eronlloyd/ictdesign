**Changes results.** `optical.otdr.compare()` fails a trace that shows no end of fiber: the
`no-end` problem is now an error, not a warning. A trace that sinks into the noise before the
end has not measured the far part of the link, and could pass. (#510)
