# Builds the read-only logger that recorded the logs in data/launches. Needs only the Xcode command line tools
# (xcode-select --install). It needs no password and writes nothing to the Mac.
all: tools/sensors

tools/sensors: tools/sensors.c
	clang -O2 -o $@ $< -framework CoreFoundation -framework IOKit -lIOReport

clean:
	rm -f tools/sensors

.PHONY: all clean
