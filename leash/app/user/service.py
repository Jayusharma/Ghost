from app.utils.crypto import new_key_pair


# Creates an admin; the public key goes in keys.json (the caller's job), not the database.
async def create_admin(conn , name , username):
    private_bytes , _ = new_key_pair()
    user_id = (await (await conn.execute(
        "INSERT INTO users(name , username , role , status ) VALUES (%s , %s , 'ADMIN' , 'ACTIVE') RETURNING id",
        (name , username),
    )).fetchone())["id"]
    return user_id , private_bytes