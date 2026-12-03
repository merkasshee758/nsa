-- NSA Task Force launcher. scripts/make-mac-app.sh copies this file and fills in the project folder.
-- Opening the app starts the backend (unless it is already running), then shows the site in its own window.
-- Quitting the app stops the backend, but only if this app started it.

property projectDir : "__PROJECT_DIR__"
property siteURL : "http://127.0.0.1:8000"
property serverStartedByApp : false

on homeFolder()
	return do shell script "echo $HOME"
end homeFolder

on dataFolder()
	return (my homeFolder()) & "/Library/Application Support/NSA Task Force"
end dataFolder

on logFile()
	return (my dataFolder()) & "/logs/app.log"
end logFile

on pidFile()
	return (my dataFolder()) & "/logs/server.pid"
end pidFile

on serverIsUp()
	try
		set answer to do shell script "/usr/bin/curl -s -m 2 " & siteURL & "/api/health || true"
		return answer contains "\"ok\""
	on error
		return false
	end try
end serverIsUp

on portUsedByOther()
	try
		set owners to do shell script "/usr/sbin/lsof -nP -iTCP:8000 -sTCP:LISTEN -t || true"
	on error
		set owners to ""
	end try
	return owners is not ""
end portUsedByOther

on fileExists(filePath)
	return (do shell script "test -e " & quoted form of filePath & " && echo yes || echo no") is "yes"
end fileExists

on failWith(message)
	display dialog message with title "NSA Task Force" buttons {"OK"} default button "OK" with icon stop
	quit
end failWith

on run
	my openApp()
end run

on reopen
	my openApp()
end reopen

on openApp()
	if my serverIsUp() then
		my showSite()
		return
	end if
	if my portUsedByOther() then
		my failWith("Port 8000 is already used by another program, so NSA Task Force cannot start its server. Quit that program, then open NSA Task Force again.")
	end if
	if not my fileExists(projectDir & "/frontend/dist/index.html") then
		my failWith("The website has not been built yet. In the project folder, run: make build")
	end if
	if not my fileExists(projectDir & "/.venv/bin/python") then
		my failWith("The Python environment (.venv) is missing from the project folder. Run: make setup")
	end if
	my startServer()
	my showSite()
end openApp

on startServer()
	set logsFolder to (my dataFolder()) & "/logs"
	set dbPath to (my dataFolder()) & "/nsa.sqlite"
	set logPath to my logFile()
	-- The subshell turns into the Python process (exec), so $! is the server's own process number.
	set startCommand to "mkdir -p " & quoted form of logsFolder & " && ( cd " & quoted form of (projectDir & "/backend") & " && NSA_DB_PATH=" & quoted form of dbPath & " exec " & quoted form of (projectDir & "/.venv/bin/python") & " -m app.serve >> " & quoted form of logPath & " 2>&1 < /dev/null ) & echo $!"
	try
		set pid to do shell script startCommand
	on error errMsg
		my failWith("The server could not be started: " & errMsg)
	end try
	set serverStartedByApp to true
	repeat with attempt from 1 to 80
		if my serverIsUp() then exit repeat
		if (do shell script "kill -0 " & pid & " 2>/dev/null && echo alive || echo gone") is "gone" then
			set serverStartedByApp to false
			my failWith("The server stopped while starting. Its log is at " & logPath & " and the most recent lines are the clue.")
		end if
		delay 0.5
	end repeat
	if not my serverIsUp() then
		my stopServer()
		my failWith("The server did not answer within 40 seconds. Its log is at " & logPath)
	end if
	my recordServerPid()
end startServer

on recordServerPid()
	-- The shell that starts the server can be a parent of the Python process, so record the process that listens.
	try
		do shell script "pid=$(/usr/sbin/lsof -nP -iTCP:8000 -sTCP:LISTEN -t 2>/dev/null | head -n 1); if [ -n \"$pid\" ]; then echo \"$pid\" > " & quoted form of (my pidFile()) & "; fi"
	end try
end recordServerPid

on showSite()
	try
		if my fileExists("/Applications/Google Chrome.app") then
			do shell script "open -na 'Google Chrome' --args --app=" & quoted form of siteURL
		else
			do shell script "open " & quoted form of siteURL
		end if
	on error errMsg
		display dialog "The window could not be opened. Open this address in your browser yourself: " & siteURL & return & return & errMsg buttons {"OK"} default button "OK" with icon caution
	end try
end showSite

on stopServer()
	if not serverStartedByApp then return
	set serverStartedByApp to false
	try
		set result to do shell script "pid=$(cat " & quoted form of (my pidFile()) & " 2>/dev/null); if ! ps -o command= -p \"$pid\" 2>/dev/null | grep -q app.serve; then pid=$(/usr/sbin/lsof -nP -iTCP:8000 -sTCP:LISTEN -t 2>/dev/null | head -n 1); fi; if [ -n \"$pid\" ] && ps -o command= -p \"$pid\" 2>/dev/null | grep -q app.serve; then kill -TERM \"$pid\"; for i in $(seq 1 60); do kill -0 \"$pid\" 2>/dev/null || break; sleep 0.25; done; fi; if [ -n \"$pid\" ] && kill -0 \"$pid\" 2>/dev/null; then echo STILL; else echo STOPPED; fi; rm -f " & quoted form of (my pidFile())
		if result is "STILL" then
			display dialog "The server did not stop. Quit it in Activity Monitor (look for python, running app.serve)." buttons {"OK"} default button "OK" with icon caution
		end if
	on error errMsg
		display dialog "The server may still be running: " & errMsg buttons {"OK"} default button "OK" with icon caution
	end try
end stopServer

on quit
	my stopServer()
	continue quit
end quit
