-- Stock Market launcher: open, restart, update or stop the dashboard (Docker) with a click.
-- launcher/build.sh compiles this into "Stock Market.app" and fills in the project folder.
property projectDir : "__PROJECT_DIR__"

on run
	set choices to {"Open app", "Restart app (fresh login and data)", "Update app (after code changes)", "Stop app"}
	set picked to choose from list choices with title "Stock Market" with prompt "What do you want to do?" default items {"Open app"} OK button name "Go" cancel button name "Cancel"
	if picked is false then return
	set picked to item 1 of picked
	if picked starts with "Open" then
		set cmd to "open"
		set msg to "Starting… the page opens in your browser when it's ready."
	else if picked starts with "Restart" then
		set cmd to "restart"
		set msg to "Restarting… about a minute."
	else if picked starts with "Update" then
		set cmd to "update"
		set msg to "Rebuilding with the latest code… a few minutes."
	else
		set cmd to "stop"
		set msg to "Stopping…"
	end if
	display notification msg with title "Stock Market"
	try
		set out to do shell script quoted form of (projectDir & "/launcher/stockctl.sh") & " " & cmd & " 2>&1"
		set lastLine to last paragraph of out
		display notification lastLine with title "Stock Market"
	on error errMsg
		display dialog "Stock Market could not " & cmd & ":" & return & return & errMsg buttons {"OK"} default button "OK" with title "Stock Market" with icon caution
	end try
end run
