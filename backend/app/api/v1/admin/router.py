from fastapi import APIRouter,Depends

from app.api.dependencies import require_admin

router=APIRouter(prefix="/admin",tags=["Admin"],dependencies=[Depends(require_admin)],)

@router.get("/access-check")
def admin_access_check():
    # Confirms that the authenticated user has admin access.
    return {"message": "Admin access verified"}
