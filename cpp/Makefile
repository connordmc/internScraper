CXX ?= clang++
CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra
LDLIBS ?= -lcurl
BIN := quantscraper

.PHONY: all clean install-launchd uninstall-launchd

all: $(BIN)

$(BIN): src/main.cpp $(wildcard src/*.hpp) third_party/json.hpp
	$(CXX) $(CXXFLAGS) src/main.cpp -o $(BIN) $(LDLIBS)

clean:
	rm -f $(BIN)

# Generate + load a launchd agent that runs the scraper on your clock.
install-launchd: $(BIN)
	./install-launchd.sh

uninstall-launchd:
	launchctl unload ~/Library/LaunchAgents/com.user.quantscraper.plist 2>/dev/null || true
	rm -f ~/Library/LaunchAgents/com.user.quantscraper.plist
	@echo "uninstalled launchd agent"
