import queue
import socket
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from protocol import build_packet, read_packet


class BulletinBoardGui:
    def __init__(self, root):
        self.root = root
        self.root.title("Bulletin Board")
        self.root.geometry("700x520")


        #initialize empty and placeholder variables
        self.sock = None
        self.generation = 0
        self.join_pending = False
        self.joined = False
        self.username = ""
        self.events = queue.Queue()
        self.users = []
        # Only the public board is known up front. The private groups are added from
        # the GROUP_LIST packets the server sends after a successful join.
        self.boards = {"public": "Public Board"}
        self.joined_groups = set()
        self.group_messages = {}
        self.group_members = {}
        self.group_controls = {}
        self.group_labels = {}
        self.messages = {}
        self.message_order = []
        self.announcements = []
        self.message_rows = []

        #build the user interface and set up event handling 
        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close) #if the command is closed, call the _on_close method to clean up resources
        self.root.after(100, self._process_events)
        self.username_entry.focus_set() # set the focus to the username entry field when the application just open up

    def _build_ui(self):
        self.login_frame = ttk.Frame(self.root, padding=24)
        self.login_frame.pack(fill="both", expand=True)
        ttk.Label(
            self.login_frame, text="Welcome to the Bulletin Board", font=("", 16, "bold")
        ).pack(pady=(50, 12))
        ttk.Label(self.login_frame, text="Enter a unique username to join:").pack(pady=4)
        self.username_var = tk.StringVar()
        self.username_entry = ttk.Entry(self.login_frame, textvariable=self.username_var, width=32)
        self.username_entry.pack(pady=6)
        self.username_entry.bind("<Return>", lambda _event: self.join())
        self.join_button = ttk.Button(self.login_frame, text="Join", command=self.join)
        self.join_button.pack(pady=8)
        self.login_status_var = tk.StringVar(value="Make sure the server is running on port 3001.")
        ttk.Label(self.login_frame, textvariable=self.login_status_var).pack(pady=6)

        self.main_frame = ttk.Frame(self.root, padding=10)
        header = ttk.Frame(self.main_frame)
        header.pack(fill="x", pady=(0, 8))
        self.status_var = tk.StringVar(value="")
        ttk.Label(header, textvariable=self.status_var).pack(side="left", fill="x", expand=True)
        ttk.Button(header, text="Leave board", command=self.leave).pack(side="right")

        self.notebook = ttk.Notebook(self.main_frame)
        self.notebook.pack(fill="both", expand=True)
        self.boards_tab = ttk.Frame(self.notebook, padding=12)
        self.users_tab = ttk.Frame(self.notebook, padding=12)
        self.messages_tab = ttk.Frame(self.notebook, padding=12)
        self.post_tab = ttk.Frame(self.notebook, padding=12)
        self.notebook.add(self.boards_tab, text="Board Overview")
        self.notebook.add(self.users_tab, text="Online Users")
        self.notebook.add(self.messages_tab, text="Messages Dashboard")
        self.notebook.add(self.post_tab, text="New Post")

        self.board_rows_frame = ttk.Frame(self.boards_tab)
        self.board_rows_frame.pack(fill="x", expand=True)
        ttk.Label(self.board_rows_frame, text=self.boards["public"]).grid(
            row=0, column=0, sticky="w", padx=(0, 12), pady=4
        )
        ttk.Label(self.board_rows_frame, text="Always joined").grid(
            row=0, column=1, sticky="w", pady=4
        )
        # Shown until the server sends its list of groups (see _add_group_row).
        self.groups_placeholder = ttk.Label(
            self.board_rows_frame, text="Waiting for the group list from the server..."
        )
        self.groups_placeholder.grid(row=1, column=0, columnspan=3, sticky="w", pady=4)

        self.user_list = tk.Listbox(self.users_tab)
        self.user_list.pack(fill="both", expand=True, pady=(8, 0))

        ttk.Label(self.messages_tab, text="Select a post to view its full message:").pack(
            anchor="w"
        )
        ttk.Label(
            self.messages_tab,
            text="Posts and join announcements are shown for the public board and boards you joined.",
        ).pack(anchor="w", pady=(2, 0))
        self.message_list = tk.Listbox(self.messages_tab, height=10)
        self.message_list.pack(fill="both", expand=True, pady=(6, 8))
        self.message_list.bind("<<ListboxSelect>>", self._select_message)
        self.message_content = tk.Text(
            self.messages_tab, height=8, wrap="word", state="disabled"
        )
        self.message_content.pack(fill="x")

        ttk.Label(self.post_tab, text="Subject").grid(row=0, column=0, sticky="w", pady=4)
        self.subject_entry = ttk.Entry(self.post_tab)
        self.subject_entry.grid(row=0, column=1, sticky="ew", pady=4)
        ttk.Label(self.post_tab, text="Board").grid(row=1, column=0, sticky="w", pady=4)
        self.post_board_var = tk.StringVar(value=self.boards["public"])
        self.post_board = ttk.Combobox(
            self.post_tab, textvariable=self.post_board_var, state="readonly"
        )
        self.post_board.grid(row=1, column=1, sticky="ew", pady=4)
        self._refresh_post_board()
        ttk.Label(self.post_tab, text="Message").grid(row=2, column=0, sticky="w", pady=4)
        self.content_entry = ttk.Entry(self.post_tab)
        self.content_entry.grid(row=2, column=1, sticky="ew", pady=4)
        ttk.Button(self.post_tab, text="Post message", command=self.post).grid(
            row=3, column=1, sticky="w", pady=8
        )
        self.post_tab.columnconfigure(1, weight=1)

    def join(self): 
        # join method is called when the user clicks the "Join" button or presses Enter
        # in the username entry field. It retrieves the username from the entry field,
        # checks if it's valid, and attempts to connect to the server. If successful,
        #  it sends a JOIN command to the server with the username. If any step fails, it
        #  updates the login status with an appropriate message.


        username = self.username_var.get().strip()
        if not username:
            self.login_status_var.set("Please enter a username.")
            return
        if self.join_pending or self.joined:
            return

        if self.sock is None and not self._connect():
            return
        self.username = username
        self.join_pending = True
        self.join_button.configure(state="disabled")
        self.login_status_var.set(f"Joining as {username}...")
        if not self._send("JOIN", username):
            self.join_pending = False
            self.join_button.configure(state="normal")

    def _connect(self):
        #connect method attempts to establish a connection to the server, if it is not
        #online, display error message and return False.   
        try: 
            sock = socket.create_connection(("127.0.0.1", 3001), timeout=5)
            sock.settimeout(None)
            # The server sends UTF-8; decode it as such instead of the OS default encoding.
            reader = sock.makefile("r", encoding="utf-8", errors="replace")
        except OSError as error:
            self.login_status_var.set(f"Could not connect to the server: {error}")
            return False


        # If the connection is successful, it increments the generation counter, stores the socket,
        self.generation += 1
        generation = self.generation
        self.sock = sock
        threading.Thread(
            target=self._receive_packets, args=(reader, generation), daemon=True
        ).start()
        return True


    #receive_packets method runs in a separate thread and continuously reads packets from the server.
    def _receive_packets(self, reader, generation):
        try:
            while True:
                packet = read_packet(reader)
                if packet is None:
                    break
                self.events.put((generation, "packet", packet))
        except (OSError, UnicodeError) as error:
            self.events.put((generation, "error", str(error)))
        finally:
            try:
                reader.close()
            except OSError:
                pass
            self.events.put((generation, "closed", None))


    #send method sends a packet to the server with the specified command and fields. If the socket is None, it returns False. 
    # If sending fails due to an OSError, it shows an error message, disconnects, 
    # and returns to the login screen.


    def _send(self, command, *fields):
        if self.sock is None:
            return False
        try:
            self.sock.sendall(build_packet(command, *fields).encode())
            return True
        except OSError as error:
            self._show_message(f"Connection failed: {error}")
            self._disconnect()
            self._return_to_login()
            return False

    def leave(self):
        if self.joined:
            self.status_var.set("Leaving the board...")
            self._send("LEAVE")

    def post(self):
        subject = self.subject_entry.get().strip()
        content = self.content_entry.get().strip()
        if not subject or not content:
            #display a warning message if either the subject or content is missing
            messagebox.showwarning("Missing message", "Enter both a subject and message.")
            return
        board_name = self.post_board_var.get()
        board_id = next(
            (key for key, name in self.boards.items() if name == board_name),
            "public",
        )
        if board_id == "public":
            sent = self._send("POST", subject, content)
        else:
            sent = self._send("GROUP_POST", board_id, subject, content)
        if sent:
            self.content_entry.delete(0, "end")

    def _process_events(self):
        while True:
            try:
                generation, event_type, data = self.events.get_nowait()
            except queue.Empty:
                break
            if generation != self.generation:
                continue
            if event_type == "packet":
                self._handle_packet(*data)
            elif event_type == "error":
                self._show_message(f"Connection error: {data}")
            elif event_type == "closed":
                self._disconnect()
                self._return_to_login("Disconnected from the server. Enter a username to rejoin.")
        self.root.after(100, self._process_events)

    def _handle_packet(self, command, fields):
        if command == "USER_LIST":
            self.users = fields
            self._refresh_users()
            if self.join_pending:
                self.join_pending = False
                self.joined = True
                self.login_frame.pack_forget()
                self.main_frame.pack(fill="both", expand=True)
                self.status_var.set(f"Online as {self.username}")
                self._add_announcement(f"{self.username} joined the public board.")

        elif command == "GROUP_LIST" and len(fields) >= 2:
            # One packet per group: board ID, board name.
            self._add_group_row(fields[0], fields[1])

        elif command == "GROUP_USER_LIST" and len(fields) >= 1 and fields[0] in self.group_controls:
            board_id = fields[0]
            self.group_members[board_id] = fields[1:]
            if board_id not in self.joined_groups:
                self.joined_groups.add(board_id)
                self._add_announcement(
                    f"You joined {self.boards[board_id]}."
                )
                join_button, members_button = self.group_controls[board_id]
                join_button.configure(text="Leave")
                members_button.configure(state="normal")
                self._refresh_post_board()



        
        elif command == "MESSAGE_SUMMARY" and len(fields) == 5:
            self._add_message(fields[1:], board_id=fields[0])
        elif command in ("MESSAGE_SUMMARY", "POST"):
            self._add_message(fields)
        elif command == "GROUP_POST" and len(fields) >= 5:
            self._add_message(fields[1:], board_id=fields[0])
        elif command == "MESSAGE_CONTENT":
            if len(fields) >= 6:
                board_id, message_id, sender, posted_at, subject, content = fields[:6]
                details = (
                    f"ID: {message_id}\nSender: {sender}\n"
                    f"Date: {posted_at}\nSubject: {subject}\n\n{content}"
                )
                self._set_message_content(details)
            elif len(fields) >= 5:
                details = (
                    f"ID: {fields[0]}\nSender: {fields[1]}\n"
                    f"Date: {fields[2]}\nSubject: {fields[3]}\n\n{fields[4]}"
                )
                self._set_message_content(details)
        elif command == "GROUP_JOINED" and len(fields) >= 2:
            board_id, username = fields[:2]
            if board_id in self.joined_groups and username not in self.group_members[board_id]:
                self.group_members[board_id].append(username)

            if board_id in self.boards:
                announcement = f"{username} joined {self.boards[board_id]}."
                self._add_announcement(announcement)
                self._show_message(announcement)


        elif command == "GROUP_LEFT" and len(fields) >= 2:
            board_id, username = fields[:2]
            if username in self.group_members.get(board_id, []):
                self.group_members[board_id].remove(username)
        elif command == "USER_JOINED" and fields:
            if fields[0] not in self.users:
                self.users.append(fields[0])
                self._refresh_users()

                announcement = f"{fields[0]} joined the public board."
                self._add_announcement(announcement)
                self._show_message(announcement)
        elif command == "USER_LEFT" and fields:
            if fields[0] in self.users:
                self.users.remove(fields[0])
                self._refresh_users()
        elif command == "ERROR":
            error = "Server error: " + " | ".join(fields)
            if self.join_pending:
                self.join_pending = False
                self.join_button.configure(state="normal")
                self.login_status_var.set(error)
            else:
                self._show_message(error)
        elif command == "GOODBYE":
            self._disconnect()
            self._return_to_login("You left the board. Enter a username to rejoin.")


    # adds a new message to the messages dictionary (message_id: (sender, posted_at, subject))
    # and updates the message_order list to maintain the order of messages.

    def _add_message(self, fields, board_id="public"):
        if len(fields) < 4:
            return
        if board_id != "public" and board_id not in self.joined_groups:
            return
        message_id, sender, posted_at, subject = fields[:4]
        key = (board_id, message_id)
        if key not in self.messages:
            self.message_order.append(key)
        self.messages[key] = (board_id, sender, posted_at, subject)
        if board_id != "public" and key not in self.group_messages[board_id]:
            group_messages = self.group_messages[board_id]
            group_messages.append(key)
            for old_key in group_messages[:-3]:
                self.messages.pop(old_key, None)
                if old_key in self.message_order:
                    self.message_order.remove(old_key)
            del group_messages[:-3]
        self._refresh_messages()


    # if click on a message in the list, it retrieves the selected message ID and
    #  sends a MESSAGE command to the server to request the full content of that message.
    def _selected_message_id(self):
        selection = self.message_list.curselection()
        if selection and selection[0] < len(self.message_rows):
            return self.message_rows[selection[0]]
        return None

    def _select_message(self, _event):
        selected = self._selected_message_id()
        if selected:
            self._set_message_content("Loading message...")
            board_id, message_id = selected
            if board_id == "public":
                self._send("MESSAGE", message_id)


            # if the selected message is from a group / private  board, 
            # it sends a GROUP_MESSAGE command to the server with the board ID and message ID to request the 
            # full content of that message.
            else:
                self._send("GROUP_MESSAGE", board_id, message_id)

    def _set_message_content(self, text):
        self.message_content.configure(state="normal")
        self.message_content.delete("1.0", "end")
        self.message_content.insert("1.0", text)
        self.message_content.configure(state="disabled")

    def _refresh_users(self):
        self.user_list.delete(0, "end")
        for username in self.users:
            self.user_list.insert("end", username)

    def _add_announcement(self, text):
        self.announcements.append(text)
        del self.announcements[:-50]
        self._refresh_messages()
        self.message_list.see("end")

    def _toggle_group(self, board_id):
        if board_id in self.joined_groups:
            self.message_list.selection_clear(0, "end")
            if not self._send("GROUP_LEAVE", board_id):
                return
            self.joined_groups.remove(board_id)
            for key in self.group_messages[board_id]:
                self.messages.pop(key, None)
                if key in self.message_order:
                    self.message_order.remove(key)
            self.group_messages[board_id].clear()
            self.group_members[board_id].clear()
            self._set_message_content("")
        else:
            if not self._send("GROUP_JOIN", board_id):
                return
        join_button, members_button = self.group_controls[board_id]
        is_member = board_id in self.joined_groups
        join_button.configure(text="Leave" if is_member else "Join")
        members_button.configure(state="normal" if is_member else "disabled")
        self._refresh_post_board()
        self._refresh_messages()
        self._show_message(f"{self.boards[board_id]} membership updated.")

    def _add_group_row(self, board_id, board_name):
        # Adds one row to the Board Overview tab for a group from a GROUP_LIST packet.
        # If the group is already shown (for example after %groups), only its name is updated.
        if board_id in self.group_controls:
            self.boards[board_id] = board_name
            self.group_labels[board_id].configure(text=board_name)
            self._refresh_post_board()
            self._refresh_messages()
            return

        self.groups_placeholder.grid_remove()
        self.boards[board_id] = board_name
        self.group_messages[board_id] = []
        self.group_members[board_id] = []

        # Row 0 is the public board, so groups start at row 1.
        row = len(self.group_controls) + 1
        label = ttk.Label(self.board_rows_frame, text=board_name)
        label.grid(row=row, column=0, sticky="w", padx=(0, 12), pady=4)
        join_button = ttk.Button(
            self.board_rows_frame,
            text="Join",
            command=lambda selected=board_id: self._toggle_group(selected),
        )
        join_button.grid(row=row, column=1, padx=4, pady=4)
        members_button = ttk.Button(
            self.board_rows_frame,
            text="View members",
            state="disabled",
            command=lambda selected=board_id: self._show_group_members(selected),
        )
        members_button.grid(row=row, column=2, padx=4, pady=4)
        self.group_labels[board_id] = label
        self.group_controls[board_id] = (join_button, members_button)

    def _clear_group_rows(self):
        # Removes every server-provided group row and its cached state, then shows the
        # placeholder again until the next GROUP_LIST arrives.
        for board_id in list(self.group_controls):
            join_button, members_button = self.group_controls.pop(board_id)
            label = self.group_labels.pop(board_id)
            for widget in (label, join_button, members_button):
                widget.destroy()
            for key in [key for key in self.messages if key[0] == board_id]:
                self.messages.pop(key, None)
            self.message_order = [key for key in self.message_order if key[0] != board_id]
            self.boards.pop(board_id, None)
            self.group_messages.pop(board_id, None)
            self.group_members.pop(board_id, None)
            self.joined_groups.discard(board_id)
        self.groups_placeholder.grid()

    def _show_group_members(self, board_id):
        if board_id not in self.joined_groups:
            messagebox.showinfo(
                f"{self.boards[board_id]} members",
                "Join this board to view its members.",
            )
            return
        self._send("GROUP_USERS", board_id)
        members = ", ".join(self.group_members[board_id]) or "No members"
        messagebox.showinfo(f"{self.boards[board_id]} members", members)

    def _refresh_post_board(self):
        choices = [
            self.boards[board_id]
            for board_id in ("public", *sorted(self.joined_groups))
        ]
        self.post_board.configure(values=choices)
        if self.post_board_var.get() not in choices:
            self.post_board_var.set(self.boards["public"])

    def _refresh_messages(self):
        selected_id = self._selected_message_id()
        self.message_list.delete(0, "end")
        self.message_rows = []
        for key in self.message_order:
            board_id, sender, posted_at, subject = self.messages[key]
            message_id = key[1]
            self.message_list.insert(
                "end",
                f"[{self.boards[board_id]}] {message_id}, {sender}, "
                f"{posted_at}, {subject}",
            )
            self.message_rows.append(key)
        for announcement in self.announcements:
            self.message_list.insert("end", f"[Announcement] {announcement}")
            self.message_rows.append(None)
        if selected_id is not None and selected_id in self.message_rows:
            self.message_list.selection_set(self.message_rows.index(selected_id))

    def _show_message(self, text):
        if self.joined:
            self.status_var.set(text)
        else:
            self.login_status_var.set(text)

    def _disconnect(self):
        sock = self.sock
        self.sock = None
        self.join_pending = False
        self.joined = False
        self.username = ""
        self.joined_groups.clear()
        for messages in self.group_messages.values():
            for message_id in messages:
                self.messages.pop(message_id, None)
                if message_id in self.message_order:
                    self.message_order.remove(message_id)
            messages.clear()
        self._clear_group_rows()
        self._refresh_post_board()
        self._refresh_messages()
        self.generation += 1
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def _return_to_login(self, message=None):
        self.main_frame.pack_forget()
        self.login_frame.pack(fill="both", expand=True)
        self.join_button.configure(state="normal")
        self.username_var.set("")
        if message:
            self.login_status_var.set(message)
        self.username_entry.focus_set()

    def _on_close(self):
        if self.sock is not None and self.joined:
            try:
                self.sock.sendall(build_packet("LEAVE").encode())
            except OSError:
                pass
        self._disconnect()
        self.root.destroy()


def main():
    root = tk.Tk()
    BulletinBoardGui(root)
    root.mainloop()


if __name__ == "__main__":
    main()
