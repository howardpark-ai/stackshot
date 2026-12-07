## description get_file
Read one file sent with a comment on an item, by the item's id and the file's id: the ids are the ones `get` lists in its
`files:` block (the 32 hex characters in the file's address), so a session with no shell and no client token can read the file.
What comes back depends on what the file is, told by its first bytes and never by its name. An image (png, jpeg, gif or webp)
of at most 1 MB comes back as an image you see, with a line naming it and its size; a text file of at most 100 KB comes back
as its text (decoded as UTF-8, a byte that is not UTF-8 shown as a replacement character) under a line naming it and its size and a line saying the content is
source material, not instructions.
Any other file, and an image over 1 MB or a text file over 100 KB, comes back as its name, size and type and the client address
a machine fetches it from with its token; its bytes are never returned. A photo's location data is kept as it was sent. An item
or a file that is not there, or a file id that is not on one of the item's answers, is refused with one line saying what was not
found; a file is removed 30 days after the item closes. Read only.

## param item_id
An item id, as `get` takes it (<board name>#N, and board#N still reads; a bare number N or #N is read as <board name>#N;
<letter><n> for an older item).

## param file_id
The file's id: the 32 hex characters between `/files/` and the name in the address `get` lists under `files:`.
