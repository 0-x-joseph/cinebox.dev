from django.db import models


class EventType(models.TextChoices):
    # Content Interactions
    PAGE_VIEW = "page_view", "Page View"
    MOVIE_VIEW = "movie_view", "Movie Viewed"  # User fetched movie by id
    TV_VIEW = "tv_view", "TV Show Viewed"  # User fetched tv show by id
    REVIEWED = "reviewed_movie", "Reviewed Movie/TV"
    EDIT_REVIEW = "edit_review", "Review Edited"
    DELETE_REVIEW = "delete_review", "Review Deleted"
    ADDED_WATCHLIST = "added_watchlist", "Added to Watchlist"
    REMOVED_WATCHLIST = "removed_watchlist", "Removed from Watchlist"
    SEARCH_QUERY = "search_query", "Searched"

    # Social Actions
    FOLLOWED_USER = "followed_user", "Followed User"
    UNFOLLOWED_USER = "unfollowed_user", "Unfollowed User"
    UPVOTE_COMMENT = "liked_review", "Upvote Comment"
    DOWNVOTE_COMMENT = "downvote_comment", "Downvote Comment"
    COMMENTED = "commented", "Commented on Review"
    REPLY_COMMENT = "reply_comment", "Replied to Comment"

    # Session
    LOGIN = "login", "User Logged In"
    LOGOUT = "logout", "User Logged Out"
    RESET_PASSWD = "reset_passwd", "Reset Password"
    FORGOT_PASSWD = "forgot_passwd", "Forgot Password"

    # Watchlist
    WATCHLIST_CREATED = "watchlist_created", "Watchlist Created"
    WATCHLIST_UPDATED = "watchlist_updated", "Watchlist Updated"
    WATCHLIST_DELETED = "watchlist_deleted", "Watchlist Deleted"
    WATCHLIST_ITEM_ADDED = "watchlist_item_added", "Added to Watchlist"
    WATCHLIST_ITEM_REMOVED = "watchlist_item_removed", "Removed from Watchlist"
    WATCHLIST_STATUS_CHANGED = "watchlist_status_changed", "Watchlist Status Changed"
    WATCHLIST_ITEM_MOVED = "watchlist_item_moved", "Watchlist Item Moved"

    # Reactions
    LIKE = "like", "Liked Media"
    DISLIKE = "dislike", "Disliked Media"
    REACTION_REMOVED = "reaction_removed", "Reaction Removed"

    # Preferences / Ratings
    MEDIA_RATED = "media_rated", "Media Rated"
    RATE_REMOVED = "rate_removed", "Rate Removed"

    # Posts
    POST_CREATED = "post_created", "Post Created"
    POST_UPDATED = "post_updated", "Post Updated"
    POST_DELETED = "post_deleted", "Post Deleted"
