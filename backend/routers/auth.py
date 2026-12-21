from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from database import get_db
import models
import schemas
from auth import hash_password, verify_password, create_token

# POST /auth/register: create the organization and its first user,
# hash the password with bcrypt, then return a login token
#   checks first that the email isn't already registered

# POST /auth/login: find the user by email and check the password hash
#   wrong email or wrong password gives the same error on purpose
#   success returns a JWT holding user_id and org_id (expires in 24h)


router = APIRouter()
@router.post("/register", response_model=schemas.Token)
def register(org_data: schemas.OrganizationCreate, user_data: schemas.UserCreate, db: Session = Depends(get_db)):
    # Check if email is already taken
    existing_org = db.query(models.Organization).filter(models.Organization.email == org_data.email).first()
    if existing_org:
        raise HTTPException(status_code=400, detail="Organization email already registered")

    # Create the organization
    new_org = models.Organization(
        name=org_data.name,
        type=org_data.type,
        email=org_data.email,
        city=org_data.city,
        state=org_data.state,
    )
    db.add(new_org)
    db.commit()
    db.refresh(new_org)

    # Create the admin user, hash their password
    new_user = models.User(
        org_id=new_org.id,
        name=user_data.name,
        email=user_data.email,
        password_hash=hash_password(user_data.password),
        role="admin",
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    # Build and return the token
    token = create_token({"user_id": new_user.id, "org_id": new_org.id})
    return {"access_token": token, "token_type": "bearer"}

@router.post("/login",response_model=schemas.Token)
def login(creds: schemas.UserLogin, db: Session= Depends(get_db)):
    user=db.query(models.User).filter(models.User.email==creds.email).first()
    if not user or not verify_password(creds.password,user.password_hash):
        raise HTTPException(
            status_code=401,
            detail="Incorrect LogIn inforamtion",
            )
    token=create_token({"user_id":user.id,"org_id":user.org_id})
    return {'access_token':token,"token_type":'bearer'}